// District 187: Sin Streets - Native LithTech Jupiter EX Dedicated Server Host (x86)
// Loads authentic Engine_Server.dll + Game\GameServer.dll and hosts a .World00p map on UDP 27888.

#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <windows.h>
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <cwchar>
#include <cstdarg>
#include <intrin.h>
#include <psapi.h>
#pragma comment(lib, "ws2_32.lib")
#pragma comment(lib, "psapi.lib")

// LithTech Jupiter EX ABI structures (verified empirically against Engine_Server.dll)
#define SI_VERSION 2

// Game mode enum (verified from SN_Info 0x220203 jump table at 0x101394D8 in GameClient.dll)
// Payload[6] (+0x16): 2=TDM, 3=Demolition(Bomb), 6=Practice(Elimination)
enum GameMode { MODE_TDM = 2, MODE_BOMB = 3, MODE_ELIMINATION = 6 };

struct LTGUID {
    uint32_t a;
    uint16_t b;
    uint16_t c;
    uint8_t  d[8];
};

typedef uint32_t LTRESULT;
typedef void* HNETSERVICE;

struct NetService {
    HNETSERVICE m_handle;
    uint32_t    m_dwFlags;
    LTGUID      m_guidService;
    char        m_sName[128]; // offset +0x18 .. +0x97
    NetService* m_pNext;      // verified at +0x98 in FreeServiceList (0x1004a9a2)
};

// Verified against CUDPDriver::HostSession (0x1007bb51), UTF-16LE strings:
// +0x0000: uint16_t m_Port (0 defaults to 0x6cf0 = 27888)
// +0x0004: wchar_t  m_sBindAddr[0x22] (0x44 bytes)
// +0x0048: uint32_t m_dwMaxConnections
// +0x004C: wchar_t  m_sName[0x1000] (0x2000 bytes)
// +0x204C: uint8_t  m_bHasPassword
// +0x204D: uint8_t  m_bUsePassword
#pragma pack(push, 1)
struct NetHost {
    uint16_t m_Port;
    uint16_t m_Pad;
    wchar_t  m_sBindAddr[0x22];
    uint32_t m_dwMaxConnections;
    wchar_t  m_sName[0x1000];
    uint8_t  m_bHasPassword;
    uint8_t  m_bUsePassword;
    uint8_t  m_Reserved[0x32];
};
#pragma pack(pop)

// Verified against CLTServerInterface::StartWorld (slot 10, 0x10062259):
// +0x0000: int m_Type (3 = STARTGAME_HOST)
// +0x0004: char m_WorldName[100]
// +0x0068: NetHost / HostInfo + extra game request data
// +0x2188: void* m_pGameInfo
// +0x218C: uint32_t m_GameInfoLen
#pragma pack(push, 1)
struct VC10EmptyString {
    char     buf[16]; // zero
    uint32_t size;    // 0
    uint32_t res;     // 15 (0x0F -> SSO inline, safe across VC14->VC10)
    uint32_t pad;     // 0
}; // sizeof == 0x1C (28 bytes)
static_assert(sizeof(VC10EmptyString) == 0x1C, "VC10EmptyString must be 0x1C");

struct ServerGameOptions {
    VC10EmptyString s[6];        // +0x00 .. +0xA7 (6 x 0x1C = 0xA8)
    uint32_t        fieldA8;     // +0xA8
    uint32_t        status;      // +0xAC (written by OnServerInitialized at 0x100568c3)
    uint8_t         tail[0x150]; // safe zeroed margin
};

struct StartGameRequest {
    int32_t  m_Type;
    char     m_WorldName[100];
    uint8_t  m_Payload[0x2188 - 0x68];
    void*    m_pGameInfo;
    uint32_t m_GameInfoLen;
    uint8_t  m_Tail[64];
};
#pragma pack(pop)

static FILE*   g_LogFile = nullptr;
static HMODULE g_hEngine = nullptr; // set in InstallEngineHooks

static void LogLine(const char* fmt, ...) {
    char buf[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    printf("%s", buf);
    fflush(stdout);
    if (g_LogFile) {
        fprintf(g_LogFile, "%s", buf);
        fflush(g_LogFile);
    }
}

typedef LTRESULT (__cdecl* KickClientFn)(void* hClient);
static HMODULE g_hGameServer = nullptr;
static KickClientFn g_OrigKickClient = nullptr;

// Hook CGameServerShell::OnClientEnterWorld (vtable slot 5, RVA 0x53490) to capture CPlayerObj*
// and set m_bClientLoaded (+0x934) = 1 & m_bReadyToRespawn (+0x935) = 1 so CPlayerObj::Update
// natively invokes CPlayerObj::Respawn() (Teleport + HP=100 + AddDefaultWeapons + MID 0x67 PS_ALIVE).
typedef void* (__thiscall* OnClientEnterWorldFn)(void* pShell, void* hClient);
static OnClientEnterWorldFn g_OrigOnClientEnterWorld = nullptr;
// Hook CGameServerShell::OnAddClient (vtable slot 15, RVA 0x4FD10) — fires when LithTech UDP
// handshake succeeds (LTGUID matched, CRC passed). If this never fires, LTGUID/firewall is the issue.
typedef void (__thiscall* OnAddClientFn)(void* pShell, void* hClient);
static OnAddClientFn g_OrigOnAddClient = nullptr;
static void* g_LastPlayerObj = nullptr;
static int   g_RespawnDelayTicks = -1;
static uint8_t g_LastPlayerState = 255; // 255=untracked; 0=PS_ALIVE; 4=PS_DEAD
static int   g_KillCount = 0;
static const int KILL_LIMIT = 30;
static int   g_BotCount = 0;
static bool  g_BotSpawnDone = false;

// Hook CClientData::GetModelRecord (GameServer.dll RVA 0x4D020, 6-byte prologue: 81 EC DC 00 00 00)
// Called by CPlayerObj::PreCreateSpecialFX (+0x7B85B) BEFORE Engine_Server creates the LTObject!
// Returning Character/Models[1] ("Player" -> 'animations\characters\base.Model00p', Skeleton=2293760,
// SkeletonPV=2293761, ViewModelFile='animations\characters\base_select.Model00p', HP=100) ensures
// LTObject gets the real player model, standing height/PlayerDims, camera socket, and MID 0x6D from tick 0.
typedef void* (__thiscall* GetModelRecordFn)(void* pClientData);
static GetModelRecordFn g_OrigGetModelRecord = nullptr;
static uint8_t* g_GetModelRecordTrampoline = nullptr;

static void* SelectFallbackPlayerModel(HMODULE hGS) {
    if (!hGS) return nullptr;
    void* pModelsDB = *(void**)((uint8_t*)hGS + 0x1F2A18);
    if (!pModelsDB) return nullptr;
    typedef uint32_t    (__thiscall* GetNumModelsFn)(void*);
    typedef void*       (__thiscall* GetModelFn)(void*, uint32_t);
    typedef float       (__thiscall* GetModelHPFn)(void*, void*);
    typedef const char* (__thiscall* GetModelFileFn)(void*, void*);

    auto pGetNumModels = (GetNumModelsFn)((uint8_t*)hGS + 0x10B9D0);
    auto pGetModel     = (GetModelFn)((uint8_t*)hGS + 0x10B9F0);
    auto pGetModelHP   = (GetModelHPFn)((uint8_t*)hGS + 0x10BF70);
    auto pGetModelFile = (GetModelFileFn)((uint8_t*)hGS + 0x10C1E0);

    uint32_t nModels = pGetNumModels(pModelsDB);
    // Pass 1: prefer canonical male operator record ("animations\characters\base.Model00p")
    for (uint32_t i = 0; i < nModels; ++i) {
        void* hMdl = pGetModel(pModelsDB, i);
        if (!hMdl) continue;
        const char* mfile = pGetModelFile(pModelsDB, hMdl);
        if (mfile && (strstr(mfile, "\\base.Model00p") || strstr(mfile, "/base.Model00p"))) {
            return hMdl;
        }
    }
    // Pass 2: any non-default, non-NPC playable model with HP >= 50
    for (uint32_t i = 0; i < nModels; ++i) {
        void* hMdl = pGetModel(pModelsDB, i);
        if (!hMdl) continue;
        float hp = pGetModelHP(pModelsDB, hMdl);
        const char* mfile = pGetModelFile(pModelsDB, hMdl);
        if (hp >= 50.0f && mfile && mfile[0] &&
            strstr(mfile, "default") == nullptr && strstr(mfile, "Default") == nullptr &&
            strstr(mfile, "\\npc\\") == nullptr && strstr(mfile, "/npc/") == nullptr) {
            return hMdl;
        }
    }
    return nullptr;
}

struct ActiveLoadoutIPC {
    uint8_t  team;
    wchar_t  nickname[16];
    uint32_t policeSlots[11];
    uint32_t gangsterSlots[11];
};

static void ParseJsonUintArray(const char* json, const char* key, uint32_t* outArr, size_t maxCount) {
    const char* p = strstr(json, key);
    if (!p) return;
    p = strchr(p, '[');
    if (!p) return;
    ++p;
    size_t idx = 0;
    while (*p && *p != ']' && idx < maxCount) {
        while (*p && (*p < '0' || *p > '9') && *p != ']') ++p;
        if (!*p || *p == ']') break;
        outArr[idx++] = (uint32_t)strtoul(p, (char**)&p, 10);
    }
}

static uint8_t MatchTeamToCostumeFaction(uint8_t matchTeam) {
    // Verified in GameClient.dll (0x1040EB00) and GameServer.dll (0x10110750):
    //   cmp byte ptr [esp+4], 0; sete al; ret 4
    // Match Team 0 (WaitRoom left / Red Skull HUD)  -> Costume[1] (01_Gangster)
    // Match Team 1 (WaitRoom right / Blue Star HUD) -> Costume[0] (00_Police / SWAT)
    return (matchTeam == 0) ? 1u : 0u;
}

static ActiveLoadoutIPC LoadActiveLoadoutIPC() {
    char ipcPath[MAX_PATH] = "..\\traffic\\active_loadout.json";
    char exePath[MAX_PATH] = {0};
    if (GetModuleFileNameA(nullptr, exePath, MAX_PATH) > 0) {
        char* slash = strrchr(exePath, '\\');
        if (slash) {
            *slash = '\0';
            char candidate[MAX_PATH] = {0};
            snprintf(candidate, sizeof(candidate), "%s\\..\\traffic\\active_loadout.json", exePath);
            if (GetFileAttributesA(candidate) != INVALID_FILE_ATTRIBUTES) {
                strncpy_s(ipcPath, candidate, _TRUNCATE);
            }
        }
    }

    ActiveLoadoutIPC cfg;
    memset(&cfg, 0, sizeof(cfg));
    cfg.team = 1; // default matchTeam=1 (SWAT / Police) when no IPC file is present
    wcsncpy_s(cfg.nickname, 16, L"Gleidison", _TRUNCATE);
    cfg.policeSlots[0]   = 2111099u; cfg.policeSlots[1]   = 1110099u;
    cfg.policeSlots[2]   = 1210099u; cfg.policeSlots[3]   = 1310099u; cfg.policeSlots[4]   = 1410099u;
    cfg.gangsterSlots[0] = 2113099u; cfg.gangsterSlots[1] = 1120006u;
    cfg.gangsterSlots[2] = 1210099u; cfg.gangsterSlots[3] = 1310099u; cfg.gangsterSlots[4] = 1410099u;

    FILE* f = fopen(ipcPath, "rb");
    if (!f) return cfg;
    char buf[4096] = {0};
    size_t n = fread(buf, 1, sizeof(buf) - 1, f);
    fclose(f);
    if (n == 0) return cfg;
    buf[n] = '\0';

    const char* pTeam = strstr(buf, "\"team\"");
    if (pTeam) {
        const char* c = strchr(pTeam, ':');
        if (c) {
            while (*c && (*c < '0' || *c > '9')) ++c;
            if (*c) cfg.team = (strtoul(c, nullptr, 10) == 1) ? 1 : 0;
        }
    }
    const char* pNick = strstr(buf, "\"nickname\"");
    if (pNick) {
        const char* q1 = strchr(pNick + 10, '"');
        const char* q2 = q1 ? strchr(q1 + 1, '"') : nullptr;
        if (q1 && q2 && q2 > q1 + 1) {
            char asciiNick[16] = {0};
            size_t len = (size_t)(q2 - (q1 + 1));
            if (len > 15) len = 15;
            memcpy(asciiNick, q1 + 1, len);
            MultiByteToWideChar(CP_UTF8, 0, asciiNick, -1, cfg.nickname, 16);
        }
    }
    ParseJsonUintArray(buf, "\"police_slots\"", cfg.policeSlots, 11);
    ParseJsonUintArray(buf, "\"gangster_slots\"", cfg.gangsterSlots, 11);
    if (cfg.policeSlots[0] == 0)   cfg.policeSlots[0]   = 2111099u;
    if (cfg.gangsterSlots[0] == 0) cfg.gangsterSlots[0] = 2113099u;
    return cfg;
}

static int32_t GetDBRecordInt32(HMODULE hGS, void* hRec, const char* attrName, int32_t defVal = 0) {
    if (!hGS || !hRec) return defVal;
    void* pLTDB = *(void**)((uint8_t*)hGS + 0x1F2A00);
    if (!pLTDB) return defVal;
    void** dbVtbl = *(void***)pLTDB;
    typedef void*   (__thiscall* GetAttrFn)(void*, void*, const char*);
    typedef int32_t (__thiscall* GetInt32Fn)(void*, void*, uint32_t, int32_t);
    void* hAttr = ((GetAttrFn)dbVtbl[0x58 / 4])(pLTDB, hRec, attrName);
    if (!hAttr) return defVal;
    return ((GetInt32Fn)dbVtbl[0x7C / 4])(pLTDB, hAttr, 0, defVal);
}

static void* FindRecordInCatByDetailInfo(HMODULE hGS, const char* catPath, uint32_t detailInfo) {
    if (!hGS || detailInfo == 0) return nullptr;
    void* pLTDB     = *(void**)((uint8_t*)hGS + 0x1F2A00);
    void* pModelsDB = *(void**)((uint8_t*)hGS + 0x1F2A18);
    if (!pLTDB || !pModelsDB) return nullptr;
    void* hDB = *(void**)((uint8_t*)pModelsDB + 0x20);
    if (!hDB) return nullptr;

    void** dbVtbl = *(void***)pLTDB;
    typedef void*    (__thiscall* GetCategoryFn)(void*, void*, const char*);
    typedef uint32_t (__thiscall* GetNumRecsFn)(void*, void*);
    typedef void*    (__thiscall* GetRecByIdxFn)(void*, void*, uint32_t);

    void* hCat = ((GetCategoryFn)dbVtbl[0x1C / 4])(pLTDB, hDB, catPath);
    if (!hCat) return nullptr;
    uint32_t n = ((GetNumRecsFn)dbVtbl[0x3C / 4])(pLTDB, hCat);
    auto pGetRec = (GetRecByIdxFn)dbVtbl[0x40 / 4];
    for (uint32_t i = 0; i < n; ++i) {
        void* hRec = pGetRec(pLTDB, hCat, i);
        if (hRec && (uint32_t)GetDBRecordInt32(hGS, hRec, "DetailInfo", 0) == detailInfo) {
            return hRec;
        }
    }
    return nullptr;
}

static void* FindPieceRecordByDetailInfo(HMODULE hGS, int teamIdx, const char* subPiece, uint32_t detailInfo) {
    if (!hGS || detailInfo == 0) return nullptr;
    const char* teamDir = (teamIdx == 1) ? "01_Gangster" : "00_Police";
    char pathMan[128], pathWoman[128];
    snprintf(pathMan,   sizeof(pathMan),   "Character/PlayerPiece/%s/Man/%s",   teamDir, subPiece);
    snprintf(pathWoman, sizeof(pathWoman), "Character/PlayerPiece/%s/Woman/%s", teamDir, subPiece);
    void* hRec = FindRecordInCatByDetailInfo(hGS, pathMan, detailInfo);
    if (!hRec) hRec = FindRecordInCatByDetailInfo(hGS, pathWoman, detailInfo);
    return hRec;
}

static void* FindWeaponRecordByDetailInfo(HMODULE hGS, uint32_t detailInfo) {
    if (!hGS || detailInfo == 0) return nullptr;
    void* pLTDB     = *(void**)((uint8_t*)hGS + 0x1F2A00);
    void* pWeaponDB = *(void**)((uint8_t*)hGS + 0x1F2E78);
    if (!pLTDB || !pWeaponDB) return nullptr;
    void* hWeaponsCat = *(void**)((uint8_t*)pWeaponDB + 0x24);
    if (!hWeaponsCat) return nullptr;

    void** dbVtbl = *(void***)pLTDB;
    typedef uint32_t (__thiscall* GetNumRecsFn)(void*, void*);
    typedef void*    (__thiscall* GetRecByIdxFn)(void*, void*, uint32_t);
    typedef void*    (__thiscall* GetWpnDataFn)(void*, void*, uint8_t);
    uint32_t nWpns = ((GetNumRecsFn)dbVtbl[0x3C / 4])(pLTDB, hWeaponsCat);
    auto pGetRec     = (GetRecByIdxFn)dbVtbl[0x40 / 4];
    auto pGetWpnData = (GetWpnDataFn)((uint8_t*)hGS + 0x118BA0);

    // DetailInfo (7-digit ItemGroup) lives on the Multiplayer WeaponData sub-record returned by 0x10118BA0!
    for (uint32_t i = 0; i < nWpns; ++i) {
        void* hWpn = pGetRec(pLTDB, hWeaponsCat, i);
        if (!hWpn) continue;
        void* hWpnData = pGetWpnData(pWeaponDB, hWpn, 0);
        if (hWpnData && (uint32_t)GetDBRecordInt32(hGS, hWpnData, "DetailInfo", 0) == detailInfo) {
            return hWpn;
        }
        if ((uint32_t)GetDBRecordInt32(hGS, hWpn, "DetailInfo", 0) == detailInfo) {
            return hWpn;
        }
    }
    return nullptr;
}

static void EnsureClientFallbackLoadout(HMODULE hGS, void* hClient) {
    if (!hGS || !hClient) return;
    void* pLTDB     = *(void**)((uint8_t*)hGS + 0x1F2A00);
    void* pWeaponDB = *(void**)((uint8_t*)hGS + 0x1F2E78);
    if (!pLTDB || !pWeaponDB) return;

    typedef void* (__cdecl* GetClientDataMgrFn)();
    typedef void* (__thiscall* GetClientDataFn)(void*, void*);
    auto pCDM = ((GetClientDataMgrFn)((uint8_t*)hGS + 0x33470))();
    uint8_t* pCD = pCDM ? (uint8_t*)((GetClientDataFn)((uint8_t*)hGS + 0x95D90))(pCDM, hClient) : nullptr;
    if (!pCD) return;

    void** pSlots = (void**)(pCD + 0x80);
    ActiveLoadoutIPC ipc = LoadActiveLoadoutIPC();
    uint8_t factionIdx = MatchTeamToCostumeFaction(ipc.team);
    const uint32_t* activeSlots = (factionIdx == 1) ? ipc.gangsterSlots : ipc.policeSlots;

    typedef void*    (__thiscall* GetWpnDataFn)(void*, void*, uint8_t);
    typedef uint32_t (__thiscall* GetWpnSlotFn)(void*, void*);
    auto pGetWpnData = (GetWpnDataFn)((uint8_t*)hGS + 0x118BA0);
    auto pGetWpnSlot = (GetWpnSlotFn)((uint8_t*)hGS + 0x11F020);

    // Clear previous match slots and apply equipped Primary [1], Secondary [2], Melee [3], Grenade [4] from active_loadout.json
    memset(pSlots, 0, 4 * sizeof(void*));
    for (int s = 0; s < 4; ++s) {
        uint32_t gid = activeSlots[s + 1];
        void* hWpn = FindWeaponRecordByDetailInfo(hGS, gid);
        if (hWpn && pGetWpnData(pWeaponDB, hWpn, 0)) {
            uint32_t wSlot = pGetWpnSlot(pWeaponDB, hWpn);
            if (wSlot < 4) pSlots[wSlot] = hWpn;
        }
    }

    // Fill any remaining empty slot with canonical defaults
    void* hWeaponsCat = *(void**)((uint8_t*)pWeaponDB + 0x24);
    void** dbVtbl = *(void***)pLTDB;
    typedef uint32_t (__thiscall* GetNumRecsFn)(void*, void*);
    typedef void*    (__thiscall* GetRecByIdxFn)(void*, void*, uint32_t);
    auto pGetNumRecs = (GetNumRecsFn)dbVtbl[0x3C / 4];
    auto pGetRecIdx  = (GetRecByIdxFn)dbVtbl[0x40 / 4];

    uint32_t nWpns = pGetNumRecs(pLTDB, hWeaponsCat);
    for (uint32_t i = 0; i < nWpns; ++i) {
        void* hWpn = pGetRecIdx(pLTDB, hWeaponsCat, i);
        if (!hWpn || !pGetWpnData(pWeaponDB, hWpn, 0)) continue;
        uint32_t slot = pGetWpnSlot(pWeaponDB, hWpn);
        if (slot < 4 && pSlots[slot] == nullptr) {
            pSlots[slot] = hWpn;
        }
        if (pSlots[0] && pSlots[1] && pSlots[2] && pSlots[3]) break;
    }
    LogLine("[+] Applied loadout slots (team=%u, reqPrimary=%u) on pClientData=%p: [0]=%p [1]=%p [2]=%p [3]=%p\n",
            (unsigned)ipc.team, activeSlots[1], (void*)pCD, pSlots[0], pSlots[1], pSlots[2], pSlots[3]);
}

static bool __fastcall HookedGetNetClientData(void* pClientData, void* /*edx*/, uint8_t* pOut);

static void* __fastcall HookedGetModelRecord(void* pClientData, void* /*edx*/) {
    void* hRec = nullptr;
    if (g_hGameServer) {
        // Always resolve BaseModel (Player male vs Player_f female) from server-side Avatar HRECORD
        // rather than calling g_OrigGetModelRecord, which reads raw client-process pointers from ILTServer::GetClientData!
        uint8_t netData[0xE0];
        memset(netData, 0, sizeof(netData));
        HookedGetNetClientData(pClientData, nullptr, netData);
        uint8_t factionIdx = MatchTeamToCostumeFaction(netData[0x38]);
        void** pCostume = (void**)(netData + 0x6C + factionIdx * 0x48);
        if (pCostume[0]) {
            typedef void* (__stdcall* GetBaseModelFn)(void* hAvatar);
            auto pGetBaseModel = (GetBaseModelFn)((uint8_t*)g_hGameServer + 0x74D50);
            hRec = pGetBaseModel(pCostume[0]);
        }
        if (!hRec && g_OrigGetModelRecord) {
            hRec = g_OrigGetModelRecord(pClientData);
        }
        if (!hRec) {
            hRec = SelectFallbackPlayerModel(g_hGameServer);
        }
        if (hRec) {
            void* pModelsDB = *(void**)((uint8_t*)g_hGameServer + 0x1F2A18);
            typedef const char* (__thiscall* GetModelFileFn)(void*, void*);
            auto pGetModelFile = (GetModelFileFn)((uint8_t*)g_hGameServer + 0x10C1E0);
            const char* mfile = pModelsDB ? pGetModelFile(pModelsDB, hRec) : "";
            LogLine("[+] GetModelRecord(pClientData=%p, matchTeam=%u, faction=%u) -> assigned player m_hModel=%p (file='%s')\n",
                    pClientData, (unsigned)netData[0x38], (unsigned)factionIdx, hRec, mfile ? mfile : "");
        }
    }
    return hRec;
}

// Hook CClientData::GetNetClientData (GameServer.dll RVA 0x4CFD0, 6-byte prologue: 56 57 8B 7C 24 0C).
// In standalone mode ILTServer::GetClientData returns false, which previously caused:
//   1) SendPlayerInfo (0x1005352B) to abort BEFORE sending MID 0x6D to the client, and
//   2) CPlayerObj::PreCreateSpecialFX (0x1007B8BC) to leave Costume[0..1] (+0x54..+0xE3) NULL,
//      causing client CCharacterFX::InitSFXType (0x101A7DBA) to overwrite m_cs.hModel with NULL
//      and abort CPlayerBodyMgr::Init (no 1st-person hands/weapon, camera stuck at floor Y!).
typedef bool (__thiscall* GetNetClientDataFn)(void* pClientData, uint8_t* pOut);
static GetNetClientDataFn g_OrigGetNetClientData = nullptr;
static uint8_t* g_GetNetClientDataTrampoline = nullptr;
static bool g_LoggedNetClientDataFallback = false;

static void* LookupDBRecord(HMODULE hGS, const char* catPath, uint32_t recIdx) {
    if (!hGS) return nullptr;
    void* pLTDB     = *(void**)((uint8_t*)hGS + 0x1F2A00);
    void* pModelsDB = *(void**)((uint8_t*)hGS + 0x1F2A18);
    if (!pLTDB || !pModelsDB) return nullptr;
    void* hDB = *(void**)((uint8_t*)pModelsDB + 0x20);
    if (!hDB) return nullptr;

    void** dbVtbl = *(void***)pLTDB;
    typedef void*    (__thiscall* GetCategoryFn)(void*, void*, const char*);
    typedef uint32_t (__thiscall* GetNumRecsFn)(void*, void*);
    typedef void*    (__thiscall* GetRecByIdxFn)(void*, void*, uint32_t);

    auto pGetCat     = (GetCategoryFn)dbVtbl[0x1C / 4];
    auto pGetNumRecs = (GetNumRecsFn)dbVtbl[0x3C / 4];
    auto pGetRecIdx  = (GetRecByIdxFn)dbVtbl[0x40 / 4];

    void* hCat = pGetCat(pLTDB, hDB, catPath);
    if (!hCat) return nullptr;
    uint32_t n = pGetNumRecs(pLTDB, hCat);
    if (n == 0) return nullptr;
    return pGetRecIdx(pLTDB, hCat, (recIdx < n) ? recIdx : 0);
}

static void PopulateTeamCostume(HMODULE hGS, int teamIdx, const uint32_t* teamSlots11,
                                uint32_t* outIds, void** outRecs) {
    uint32_t defAvatar = (teamIdx == 1) ? 2113099u : 2111099u;
    uint32_t avatarGid = teamSlots11[0] ? teamSlots11[0] : defAvatar;
    void* hAvatar = FindPieceRecordByDetailInfo(hGS, teamIdx, "00_Avatar", avatarGid);
    if (!hAvatar) {
        avatarGid = defAvatar;
        hAvatar = LookupDBRecord(hGS, (teamIdx == 1)
            ? "Character/PlayerPiece/01_Gangster/Man/00_Avatar"
            : "Character/PlayerPiece/00_Police/Man/00_Avatar", 0);
    }

    // Start from the Avatar record's own default Body/Leg/Hair/Eye/Mask (handles Male & Female operators natively!)
    uint32_t bodyGid = (uint32_t)GetDBRecordInt32(hGS, hAvatar, "DefaultBody", 0);
    uint32_t legGid  = (uint32_t)GetDBRecordInt32(hGS, hAvatar, "DefaultLeg",  0);
    uint32_t hairGid = (uint32_t)GetDBRecordInt32(hGS, hAvatar, "DefaultHair", 0);
    uint32_t eyeGid  = (uint32_t)GetDBRecordInt32(hGS, hAvatar, "DefaultEye",  0);
    uint32_t maskGid = (uint32_t)GetDBRecordInt32(hGS, hAvatar, "DefaultMask", 0);

    // Apply any explicit costume overrides from slots[5..9] (prefix 22=Hair, 23=Body, 24=Leg, 25=Eye, 26=Mask)
    for (int i = 5; i <= 9; ++i) {
        uint32_t gid = teamSlots11[i];
        if (!gid) continue;
        uint32_t pfx = gid / 100000u;
        if      (pfx == 23 && FindPieceRecordByDetailInfo(hGS, teamIdx, "02_Body", gid)) bodyGid = gid;
        else if (pfx == 24 && FindPieceRecordByDetailInfo(hGS, teamIdx, "03_Leg",  gid)) legGid  = gid;
        else if (pfx == 22 && FindPieceRecordByDetailInfo(hGS, teamIdx, "01_Hair", gid)) hairGid = gid;
        else if (pfx == 25 && FindPieceRecordByDetailInfo(hGS, teamIdx, "04_Eye",  gid)) eyeGid  = gid;
        else if (pfx == 26 && FindPieceRecordByDetailInfo(hGS, teamIdx, "05_Mask", gid)) maskGid = gid;
    }

    if (!bodyGid) bodyGid = (teamIdx == 1) ? 2313002u : 2311002u;
    if (!legGid)  legGid  = (teamIdx == 1) ? 2413005u : 2411002u;

    void* hBody = FindPieceRecordByDetailInfo(hGS, teamIdx, "02_Body", bodyGid);
    void* hLeg  = FindPieceRecordByDetailInfo(hGS, teamIdx, "03_Leg",  legGid);
    void* hHair = hairGid ? FindPieceRecordByDetailInfo(hGS, teamIdx, "01_Hair", hairGid) : nullptr;
    void* hEye  = eyeGid  ? FindPieceRecordByDetailInfo(hGS, teamIdx, "04_Eye",  eyeGid)  : nullptr;
    void* hMask = maskGid ? FindPieceRecordByDetailInfo(hGS, teamIdx, "05_Mask", maskGid) : nullptr;

    // Canonical Costume[0..5] order verified in CPlayerWeaponPV::Select -> PVArmRenderDataChange (0x1001EC00):
    //   [0]=00_Avatar (+0xA8), [1]=02_Body (+0xAC -> PVModelFile & PVMaterial for 1st-person arms/hands!),
    //   [2]=03_Leg (+0xB0), [3]=01_Hair (+0xB4), [4]=04_Eye (+0xB8), [5]=05_Mask (+0xBC).
    outIds[0]  = avatarGid * 100u; outRecs[0] = hAvatar;
    outIds[1]  = hBody ? (bodyGid * 100u) : 0u; outRecs[1] = hBody;
    outIds[2]  = hLeg  ? (legGid  * 100u) : 0u; outRecs[2] = hLeg;
    outIds[3]  = hHair ? (hairGid * 100u) : 0u; outRecs[3] = hHair;
    outIds[4]  = hEye  ? (eyeGid  * 100u) : 0u; outRecs[4] = hEye;
    outIds[5]  = hMask ? (maskGid * 100u) : 0u; outRecs[5] = hMask;
}

static bool __fastcall HookedGetNetClientData(void* pClientData, void* /*edx*/, uint8_t* pOut) {
    bool ok = g_OrigGetNetClientData ? g_OrigGetNetClientData(pClientData, pOut) : false;
    if (!pOut || !g_hGameServer) return ok;

    uint32_t* pPoliceIds     = (uint32_t*)(pOut + 0x54);
    void**    pPoliceCostume = (void**)(pOut + 0x6C);
    uint32_t* pGangsterIds     = (uint32_t*)(pOut + 0x9C);
    void**    pGangsterCostume = (void**)(pOut + 0xB4);

    // Always resolve server-side HRECORD pointers via PopulateTeamCostume (raw client UDP buffer
    // contains client-process pointers in pPoliceCostume/pGangsterCostume due to separate process heaps).
    ActiveLoadoutIPC ipc = LoadActiveLoadoutIPC();
    if (*(wchar_t*)pOut == 0) {
        wcsncpy_s((wchar_t*)pOut, 16, ipc.nickname, _TRUNCATE);
    }
    pOut[0x38] = (ipc.team == 1) ? 1 : 0; // active team (0=Police/SWAT, 1=Gangster)
    *(uint16_t*)(pOut + 0x3A) = 0;        // nUserUID = 0 (matches SN_BaseUserList local uid=0)

    PopulateTeamCostume(g_hGameServer, 0, ipc.policeSlots,   pPoliceIds,   pPoliceCostume);
    PopulateTeamCostume(g_hGameServer, 1, ipc.gangsterSlots, pGangsterIds, pGangsterCostume);

    if (!g_LoggedNetClientDataFallback) {
        g_LoggedNetClientDataFallback = true;
        LogLine("[+] GetNetClientData(orig=%d, team=%u) -> populated Police(id0=%u,Body=%u,Avatar=%p,Body=%p) & Gangster(id0=%u,Body=%u,Avatar=%p,Body=%p)\n",
                (int)ok, (unsigned)pOut[0x38],
                pPoliceIds[0], pPoliceIds[1], pPoliceCostume[0], pPoliceCostume[1],
                pGangsterIds[0], pGangsterIds[1], pGangsterCostume[0], pGangsterCostume[1]);
    }
    return true;
}

static void* __fastcall HookedOnClientEnterWorld(void* pShell, void* /*edx*/, void* hClient) {
    g_LoggedNetClientDataFallback = false; // log fresh loadout on each client connection
    EnsureClientFallbackLoadout(g_hGameServer, hClient);
    void* pPlayer = g_OrigOnClientEnterWorld ? g_OrigOnClientEnterWorld(pShell, hClient) : nullptr;
    LogLine("[HOOK] OnClientEnterWorld(hClient=%p) -> CPlayerObj=%p\n", hClient, pPlayer);
    if (pPlayer) {
        g_LastPlayerObj = pPlayer;
        g_RespawnDelayTicks = 90; // ~1.5s after world entry so client finishes InWorld handshake
    }
    return pPlayer;
}

static void __fastcall HookedOnAddClient(void* pShell, void* /*edx*/, void* hClient) {
    LogLine("[HOOK] OnAddClient(hClient=%p) — UDP handshake ACCEPTED by LithTech engine\n", hClient);
    if (g_OrigOnAddClient) g_OrigOnAddClient(pShell, hClient);
}

// GameServer.dll RVA 0x5FA20 signature (verified at 0x100960AF..0x100960C5):
// void __cdecl GameServerLog(void* pLogger, const char* fmt, ...)
static void __cdecl HookedGameServerLog(void* pLogger, const char* fmt, ...) {
    (void)pLogger;
    if (!fmt || !fmt[0]) return;
    char buf[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);

    void** pRet = (void**)_AddressOfReturnAddress();
    uintptr_t rva = (g_hGameServer && pRet) ? ((uintptr_t)pRet[0] - (uintptr_t)g_hGameServer) : 0;
    if (rva == 0x960C0 && pRet) {
        // Called from 0x10096060 (eClientConnectionState_Error): pRet[9] is caller retAddr, pRet[12] is reason string
        uintptr_t callerRva = (uintptr_t)pRet[9] - (uintptr_t)g_hGameServer;
        const char* reason = (const char*)pRet[12];
        LogLine("[GameServer] %s (caller RVA=0x%X, reason='%s')\n",
                buf, (unsigned)callerRva, (reason && !IsBadStringPtrA(reason, 256)) ? reason : "");
    } else {
        LogLine("[GameServer][RVA=0x%X] %s\n", (unsigned)rva, buf);
    }
}

static LTRESULT __cdecl HookedKickClient(void* hClient) {
    void* retAddr = _ReturnAddress();
    uintptr_t rva = g_hGameServer ? ((uintptr_t)retAddr - (uintptr_t)g_hGameServer) : 0;
    LogLine("[HOOK] ILTServer::KickClient(hClient=%p) called from abs=%p (GameServer RVA=0x%X)\n",
            hClient, retAddr, (unsigned)rva);
    return g_OrigKickClient ? g_OrigKickClient(hClient) : 0;
}

static bool InstallDetour6(uint8_t* fn, const uint8_t expected[6], void* hookFn,
                           uint8_t** outTrampoline, const char* label) {
    if (memcmp(fn, expected, 6) != 0) {
        LogLine("[-] %s prologue mismatch at %p\n", label, (void*)fn);
        return false;
    }
    uint8_t* tramp = (uint8_t*)VirtualAlloc(nullptr, 32, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!tramp) return false;
    memcpy(tramp, fn, 6);
    tramp[6] = 0xE9;
    int32_t backRel = (int32_t)((fn + 6) - (tramp + 11));
    memcpy(tramp + 7, &backRel, 4);
    *outTrampoline = tramp;

    DWORD oldProt = 0;
    if (!VirtualProtect(fn, 6, PAGE_EXECUTE_READWRITE, &oldProt)) return false;
    fn[0] = 0xE9;
    int32_t rel = (int32_t)((uint8_t*)hookFn - (fn + 5));
    memcpy(fn + 1, &rel, 4);
    fn[5] = 0x90;
    VirtualProtect(fn, 6, oldProt, &oldProt);
    FlushInstructionCache(GetCurrentProcess(), fn, 6);
    LogLine("[+] Installed %s hook at %p\n", label, (void*)fn);
    return true;
}
// Prologue is 9 bytes: 55 8B EC 81 EC 0C 01 00 00 (push ebp; mov ebp, esp; sub esp, 0x10c)
typedef void (__cdecl* WriteModelFilesFn)(void* pObj, void* pPacket);
static WriteModelFilesFn g_OrigWriteModelFiles = nullptr;
static void* g_LastValidModel = nullptr;
static uint8_t* g_WriteModelTrampoline = nullptr;

static void __cdecl HookedWriteModelFiles(void* pObj, void* pPacket) {
    if (pObj) {
        uint16_t objId = *(uint16_t*)((uint8_t*)pObj + 0x66);
        void** ppModel = (void**)((uint8_t*)pObj + 0x110);
        if (*ppModel) {
            const char* fname = *(const char**)(*ppModel);
            g_LastValidModel = *ppModel;
            LogLine("[ModelSync] objId=%u model='%s'\n", (unsigned)objId,
                    (fname && !IsBadStringPtrA(fname, 256)) ? fname : "<bad>");
        } else {
            LogLine("[ModelSync][WARN] objId=%u has NULL m_pModel! fallback=%p\n",
                    (unsigned)objId, g_LastValidModel);
            if (g_LastValidModel) {
                *ppModel = g_LastValidModel;
                g_OrigWriteModelFiles(pObj, pPacket);
                *ppModel = nullptr;
                return;
            }
        }
    }
    g_OrigWriteModelFiles(pObj, pPacket);
}

static void InstallEngineHooks(HMODULE hEngine) {
    if (!hEngine) return;
    g_hEngine = hEngine;
    uint8_t* fn = (uint8_t*)hEngine + 0x5DD7D;
    // Verify expected 9-byte prologue
    static const uint8_t expected[9] = { 0x55, 0x8B, 0xEC, 0x81, 0xEC, 0x0C, 0x01, 0x00, 0x00 };
    if (memcmp(fn, expected, 9) != 0) {
        LogLine("[-] sm_WriteModelFiles prologue mismatch at %p\n", (void*)fn);
        return;
    }
    g_WriteModelTrampoline = (uint8_t*)VirtualAlloc(nullptr, 32, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!g_WriteModelTrampoline) return;
    memcpy(g_WriteModelTrampoline, fn, 9);
    g_WriteModelTrampoline[9] = 0xE9;
    int32_t backRel = (int32_t)((fn + 9) - (g_WriteModelTrampoline + 14));
    memcpy(g_WriteModelTrampoline + 10, &backRel, 4);
    g_OrigWriteModelFiles = (WriteModelFilesFn)g_WriteModelTrampoline;

    DWORD oldProt = 0;
    if (VirtualProtect(fn, 9, PAGE_EXECUTE_READWRITE, &oldProt)) {
        fn[0] = 0xE9;
        int32_t rel = (int32_t)((uint8_t*)&HookedWriteModelFiles - (fn + 5));
        memcpy(fn + 1, &rel, 4);
        memset(fn + 5, 0x90, 4);
        VirtualProtect(fn, 9, oldProt, &oldProt);
        FlushInstructionCache(GetCurrentProcess(), fn, 9);
        LogLine("[+] Installed sm_WriteModelFiles hook at %p (RVA 0x5DD7D)\n", (void*)fn);
    }
}

// ============================================================
// ILTServer slot 55 arg probe: hook the fn-ptr table entry directly
// (same mechanism as KickClient hook) to capture what GameServer.dll
// passes as ObjectCreateStruct*.  Log once per unique class-name string.
// ============================================================
typedef uint32_t (__cdecl* CreateObjSlot55Fn)(void* pOCS);
static CreateObjSlot55Fn g_OrigCreateObjSlot55 = nullptr;

static uint32_t __cdecl HookedCreateObjSlot55(void* pOCS) {
    static int s_LogCount = 0;
    if (s_LogCount < 20 && pOCS && !IsBadReadPtr(pOCS, 128)) {
        s_LogCount++;
        uint32_t* dw = (uint32_t*)pOCS;
        LogLine("[SLOT55-ARG] CreateObject call #%d: pOCS=%p dw[0..3]=%08X %08X %08X %08X\n",
                s_LogCount, pOCS, dw[0], dw[1], dw[2], dw[3]);
        // Scan first 256 bytes for a printable ASCII string (class name)
        const char* p = (const char*)pOCS;
        for (int off = 0; off + 4 < 256; off++) {
            if (p[off] >= 0x20 && p[off] < 0x7F && p[off+1] >= 0x20 &&
                p[off+2] >= 0x20 && p[off+3] >= 0x20) {
                // Count run length
                int run = 0;
                while (off + run < 256 && p[off+run] >= 0x20 && p[off+run] < 0x7F) run++;
                if (run >= 3) {
                    char tmp[64] = {0};
                    int n = run < 63 ? run : 63;
                    memcpy(tmp, p + off, n);
                    LogLine("[SLOT55-ARG]   str @ +%d (len %d): '%s'\n", off, run, tmp);
                    off += run - 1; // skip the string
                }
            }
        }
    }
    return g_OrigCreateObjSlot55(pOCS);
}

static void InstallSlot55ArgProbe(HMODULE hGS) {
    LogLine("[SLOT55-ARG] InstallSlot55ArgProbe hGS=%p\n", (void*)hGS);
    if (!hGS) return;
    uint8_t* pLTServer = *(uint8_t**)((uint8_t*)hGS + 0x1E5AA8);
    LogLine("[SLOT55-ARG] pLTServer=%p\n", (void*)pLTServer);
    if (!pLTServer) { LogLine("[SLOT55-ARG] g_pLTServer is NULL\n"); return; }

    CreateObjSlot55Fn* pSlot = (CreateObjSlot55Fn*)(pLTServer + 0x0DC);
    g_OrigCreateObjSlot55 = *pSlot;

    DWORD oldProt = 0;
    if (VirtualProtect(pSlot, sizeof(void*), PAGE_READWRITE, &oldProt)) {
        *pSlot = &HookedCreateObjSlot55;
        VirtualProtect(pSlot, sizeof(void*), oldProt, &oldProt);
        LogLine("[SLOT55-ARG] Hooked ILTServer slot 55 (offset 0x0DC) @ %p (orig=%p)\n",
                (void*)pSlot, (void*)g_OrigCreateObjSlot55);
    } else {
        LogLine("[SLOT55-ARG] VirtualProtect failed for slot 55 @ %p\n", (void*)pSlot);
    }
}

// ============================================================
// ILTServer::CreateObject SLOT PROBE
// Goal: identify which ILTServer fn-ptr table slot is CreateObject.
// Method: 5-byte JMP hook on Engine_Server.dll 0x1006c2d6 (CreateObject
//         wrapper). On each call, walk the EBP frame chain to find the
//         first return address inside GameServer.dll, then heuristically
//         decode the call-site bytes to extract the slot offset.
// Once the slot is confirmed in the log, hardcode it and implement bots.
// ============================================================

static uint8_t* g_COWTrampoline        = nullptr; // trampoline for original fn
static bool     g_COWProbeInstalled    = false;

// Heuristic: given a GameServer.dll return address, scan backwards for
// the indirect-call instruction and the preceding slot-load to infer slot#.
static void AnalyzeGSCallSite(uint8_t* retAddr, uint8_t* gsBase) {
    // The call was: call [reg] or call reg — 2 bytes (FF D0..FF D7, or FF 10..FF 17)
    uint8_t* callInst = retAddr - 2;
    bool isCallReg = (callInst[0] == 0xFF && (callInst[1] & 0xF8) == 0xD0);  // FF D0-D7
    bool isCallMem = (callInst[0] == 0xFF && (callInst[1] & 0xC7) == 0x10);  // FF /2 [reg]
    if (!isCallReg && !isCallMem) {
        LogLine("  [SLOT-PROBE] call-site bytes: %02X %02X — not FF D? or FF /2, manual check needed\n",
                callInst[0], callInst[1]);
        return;
    }

    // Scan back up to 16 bytes for the register-load pattern:
    //   8B Cx NN        = mov reg, [reg + disp8]   (disp8 = slot*4, N <= 127)
    //   8B Cx NN NN NN NN = mov reg, [reg + disp32]  (slot >= 32)
    for (int back = 3; back <= 16; back++) {
        uint8_t* p = callInst - back;
        if (p < gsBase) break;
        // 8B /r with disp8 (mod=01): bytes 8B [ModRM with mod=01] [disp8]
        if (p[0] == 0x8B && (p[1] & 0xC0) == 0x40) {
            uint8_t disp8 = p[2];
            if (disp8 % 4 == 0 && disp8 <= 136 * 4) {
                LogLine("  [SLOT-PROBE] -> ILTServer slot %u (disp8=+0x%02X, instr @ RVA 0x%05X)\n",
                        (unsigned)(disp8 / 4), (unsigned)disp8,
                        (uint32_t)(p - gsBase));
                return;
            }
        }
        // 8B /r with disp32 (mod=10): bytes 8B [ModRM with mod=10] [4-byte disp]
        if (p[0] == 0x8B && (p[1] & 0xC0) == 0x80 && back >= 6) {
            uint32_t disp32 = 0;
            memcpy(&disp32, p + 2, 4);
            if (disp32 % 4 == 0 && disp32 <= 136 * 4) {
                LogLine("  [SLOT-PROBE] -> ILTServer slot %u (disp32=+0x%03X, instr @ RVA 0x%05X)\n",
                        (unsigned)(disp32 / 4), disp32,
                        (uint32_t)(p - gsBase));
                return;
            }
        }
    }
    LogLine("  [SLOT-PROBE] -> could not auto-identify slot from call site — check disassembly at GS RVA 0x%05X\n",
            (uint32_t)(retAddr - gsBase));
}

// Called from CreateObjProbeThunk (cdecl, pCallerEbp = thunk's EBP).
// pCallerEbp layout: [0]=old_EBP (from 0x1006e742 frame), [1]=retAddr_to_0x1006e742
//
// Strategy: world-loading creates many objects internally (all Engine_Server.dll frames).
// Player-spawn calls originate from GameServer.dll (via ILTServer fn-ptr dispatch).
// Only log calls where the EBP chain reaches GameServer.dll — those identify the slot.
static void __cdecl RecordCreateObjProbe(uint16_t objType, uint32_t* pCallerEbp) {
    static int s_GsCalls  = 0;   // GS-originated calls logged (limit 5)
    static int s_Internal = 0;   // engine-internal calls skipped (for diagnostics)
    if (s_GsCalls >= 5 || !g_hGameServer) return;

    uint8_t* gsBase = (uint8_t*)g_hGameServer;
    uint8_t* eBase  = (uint8_t*)g_hEngine;

    // First pass: quick scan for a GameServer.dll return address (don't log yet)
    uint32_t gsRetAddr = 0;
    uint32_t* ebp = pCallerEbp;
    for (int i = 0; i < 20 && ebp; i++) {
        if ((uint32_t)ebp < 0x10000 || (uint32_t)ebp > 0x7FFF0000) break;
        uint32_t ra = ebp[1];
        if (gsBase && ra >= (uint32_t)gsBase && ra < (uint32_t)gsBase + 0x1A0000) {
            gsRetAddr = ra; break;
        }
        uint32_t next = ebp[0];
        if (next <= (uint32_t)ebp) break;
        ebp = (uint32_t*)next;
    }

    if (!gsRetAddr) {
        s_Internal++;
        return; // engine-internal call — not via ILTServer from GameServer.dll
    }

    s_GsCalls++;
    LogLine("[SLOT-PROBE] === CreateObject(objType=0x%04X) GS call #%d (skipped %d internal) ===\n",
            (unsigned)objType, s_GsCalls, s_Internal);

    // Dump CreateObject args from probe thunk's pCallerEbp:
    // pCallerEbp[2]=hParent, [3]=pOCS, [4]=hClass
    void* hParent = (void*)pCallerEbp[2];
    void* argPOCS  = (void*)pCallerEbp[3];
    void* hClass   = (void*)pCallerEbp[4];
    LogLine("[SLOT-PROBE]   args: hParent=%p pOCS=%p hClass=%p\n", hParent, argPOCS, hClass);
    if (argPOCS && !IsBadReadPtr(argPOCS, 48)) {
        uint32_t* dw = (uint32_t*)argPOCS;
        LogLine("[SLOT-PROBE]   pOCS dw[0..6]: %08X %08X %08X | %08X %08X %08X %08X\n",
                dw[0], dw[1], dw[2], dw[3], dw[4], dw[5], dw[6]);
        float* fv = (float*)argPOCS;
        LogLine("[SLOT-PROBE]   pOCS as float[1..7]: %.2f %.2f %.2f | %.2f %.2f %.2f %.2f\n",
                fv[1], fv[2], fv[3], fv[4], fv[5], fv[6], fv[7]);
    }

    // Second pass: log full chain until GameServer.dll frame, then analyse the call site
    ebp = pCallerEbp;
    for (int i = 0; i < 20 && ebp; i++) {
        if ((uint32_t)ebp < 0x10000 || (uint32_t)ebp > 0x7FFF0000) break;
        uint32_t retAddr = ebp[1];
        const char* mod = "unknown";
        uint32_t rva = retAddr;
        bool inGS = false;
        if (gsBase && retAddr >= (uint32_t)gsBase && retAddr < (uint32_t)gsBase + 0x1A0000) {
            mod = "GameServer.dll"; rva = retAddr - (uint32_t)gsBase; inGS = true;
        } else if (eBase && retAddr >= (uint32_t)eBase && retAddr < (uint32_t)eBase + 0x150000) {
            mod = "Engine_Server.dll"; rva = retAddr - (uint32_t)eBase;
        }
        LogLine("  frame[%d]: 0x%08X (%s RVA 0x%05X)\n", i, retAddr, mod, rva);
        if (inGS) {
            AnalyzeGSCallSite((uint8_t*)retAddr, gsBase);
            break;
        }
        uint32_t next = ebp[0];
        if (next <= (uint32_t)ebp) break;
        ebp = (uint32_t*)next;
    }
}

// Naked thunk — receives control via 5-byte JMP patched over Engine_Server.dll 0x1006c2d6.
// Calling convention: __thiscall (ecx = CServerMgr*, first stack arg = objType @ [ESP+0] = ret).
// After `push ebp; mov ebp, esp`: [EBP+4]=retAddr_to_caller, [EBP+8]=objType (first stack arg).
__declspec(naked) static void CreateObjProbeThunk() {
    __asm {
        push    ebp
        mov     ebp, esp
        push    ecx                             // save 'this' (thiscall)
        movzx   eax, word ptr [ebp + 8]         // arg1 = objType (first stack arg)
        cmp     ax, 0xFFFF
        je      probe_skip
        push    ebp                             // arg2: our EBP (chain: [0]=old_EBP, [1]=retAddr)
        push    eax                             // arg1: objType
        call    RecordCreateObjProbe
        add     esp, 8
    probe_skip:
        pop     ecx                             // restore 'this'
        pop     ebp
        jmp     dword ptr [g_COWTrampoline]     // execute original prologue bytes, continue at fn+10
    }
}

// OCS wrapper matches GameServer.dll SpawnObject stack layout (RVA 0xD3FBD):
// pOCS = wrapper_base + 0x08; pos at pOCS+0x04..+0x0C; rot quat at pOCS+0x14..+0x20
struct D187_OCS_Wrapper {
    uint8_t  prePad[8];  // 8-byte prefix before pOCS (zeroed)
    uint32_t hdr;        // pOCS+0x00: zeroed header
    float    pos[3];     // pOCS+0x04..+0x0C: x, y, z
    uint32_t flags;      // pOCS+0x10: zeroed
    float    rot[4];     // pOCS+0x14..+0x20: qx, qy, qz, qw (identity = 0,0,0,1.0)
    uint8_t  tail[64];   // extra zeroed tail for any unseen fields
};
typedef void* (__cdecl* D187_FindClassFn)(int, const char*);
typedef void* (__cdecl* D187_CreateObjFn)(void* hParent, void* pOCS, void* hClass);

static void SpawnBots(HMODULE hGS) {
    if (!hGS || g_BotSpawnDone || g_BotCount <= 0) return;
    g_BotSpawnDone = true;

    uint8_t* gsBase = (uint8_t*)hGS;

    void* pLTServer = *(void**)(gsBase + 0x1E5AA8);
    if (!pLTServer) { LogLine("[BOT] pLTServer NULL — aborting\n"); return; }

    D187_CreateObjFn pCreateObj = (D187_CreateObjFn)(((void**)pLTServer)[0xDC / 4]);

    // FindClass IAT thunk at GS .rdata RVA 0x18C290 (patched at runtime by OS loader)
    D187_FindClassFn pFindClass = *(D187_FindClassFn*)(gsBase + 0x18C290);
    void* hClass = nullptr;
    if (pFindClass && !IsBadCodePtr((FARPROC)pFindClass)) {
        __try { hClass = pFindClass(0, "CPlayerObj"); }
        __except (EXCEPTION_EXECUTE_HANDLER) { hClass = nullptr; }
    }
    LogLine("[BOT] FindClass(\"CPlayerObj\") -> hClass=%p\n", hClass);

    // Spawn positions clustered near the two team-starts (SWAT + Gangster) of Arrival.
    // Human spawns at (-2885,165,-970) as observed in 85s UDP soak test. We fan 15 slots
    // out in a diamond around that + a mirror cluster for enemy team coverage.
    static const float kBotPos[][3] = {
        { -2820.0f, 165.0f, -920.0f },
        { -2760.0f, 165.0f, -870.0f },
        { -2700.0f, 165.0f, -820.0f },
        { -2640.0f, 165.0f, -770.0f },
        { -2580.0f, 165.0f, -720.0f },
        { -2520.0f, 165.0f, -670.0f },
        { -2460.0f, 165.0f, -620.0f },
        { -2400.0f, 165.0f, -570.0f },
        {  2820.0f, 165.0f,  920.0f },
        {  2760.0f, 165.0f,  870.0f },
        {  2700.0f, 165.0f,  820.0f },
        {  2640.0f, 165.0f,  770.0f },
        {  2580.0f, 165.0f,  720.0f },
        {  2520.0f, 165.0f,  670.0f },
        {  2460.0f, 165.0f,  620.0f },
    };
    const int kMaxBots = (int)(sizeof(kBotPos) / sizeof(kBotPos[0])); // 15
    int actualBots = g_BotCount < kMaxBots ? g_BotCount : kMaxBots;
    int spawned = 0;
    for (int i = 0; i < actualBots; i++) {
        D187_OCS_Wrapper ocs; memset(&ocs, 0, sizeof(ocs));
        ocs.pos[0] = kBotPos[i][0];
        ocs.pos[1] = kBotPos[i][1];
        ocs.pos[2] = kBotPos[i][2];
        ocs.rot[3] = 1.0f; // identity quaternion w=1
        void* pOCS = &ocs.hdr; // 8 bytes into wrapper
        void* hBot = nullptr;
        __try { hBot = pCreateObj(nullptr, pOCS, hClass); }
        __except (EXCEPTION_EXECUTE_HANDLER) {
            LogLine("[BOT] bot%d: CreateObject exception\n", i);
            continue;
        }
        if (hBot) {
            LogLine("[BOT] bot%d spawned: hObj=%p pos=(%.1f,%.1f,%.1f)\n",
                    i, hBot, kBotPos[i][0], kBotPos[i][1], kBotPos[i][2]);
            spawned++;
        } else {
            LogLine("[BOT] bot%d: CreateObject returned NULL\n", i);
        }
    }
    LogLine("[BOT] SpawnBots done: %d/%d spawned\n", spawned, actualBots);
}

static void InstallCreateObjProbe(HMODULE hEngine, HMODULE hGS) {
    if (!hEngine || !hGS) return;

    // Engine_Server.dll RVA 0x6C2D6 = CreateObject wrapper (VA 0x1006c2d6)
    uint8_t* target = (uint8_t*)hEngine + 0x6C2D6;

    // Log the first 10 bytes so we can verify even if the hook fails
    LogLine("[PROBE] Engine_Server.dll+0x6C2D6 first 10 bytes:");
    for (int i = 0; i < 10; i++) LogLine(" %02X", target[i]);
    LogLine("\n");

    // Determine minimum instruction-aligned patch size (must be >= 5 for a rel32 JMP).
    // We walk the common x86 prologue instruction lengths until we cover at least 5 bytes.
    // Verified against 0x1006c2d6 first 10 bytes: 55 8B EC 56 8B 75 08 B8 FF FF
    //   55       push ebp        (1)
    //   8B EC    mov ebp, esp    (2)  → 3 bytes, need more
    //   56       push esi        (1)  → 4 bytes, need more
    //   8B 75 08 mov esi,[ebp+8] (3)  → 7 bytes, >= 5 ✓
    // patchLen = 7 for this function; computed at runtime for resilience.
    static const auto instrLen = [](const uint8_t* p) -> int {
        uint8_t op = p[0], rm = (p[1] >> 0) & 7, mod = (p[1] >> 6);
        if ((op >= 0x50 && op <= 0x5F) || op == 0x90 || op == 0xC3 || op == 0xC9) return 1;
        if (op == 0x68) return 5;
        if (op == 0x6A) return 2;
        if (op >= 0xB8 && op <= 0xBF) return 5;
        if (op == 0x81) return 6;
        if (op == 0x83) return 3;
        if (op == 0x8B || op == 0x89) {
            if (mod == 3) return 2;
            int base = (rm == 4) ? 1 : 0; // SIB byte
            if (mod == 0) return (rm == 5) ? 6 : 2 + base;
            if (mod == 1) return 3 + base;
            if (mod == 2) return 6 + base;
        }
        return 1; // safe fallback
    };
    int patchLen = 0;
    while (patchLen < 5) patchLen += instrLen(target + patchLen);
    LogLine("[PROBE] Computed patchLen=%d for Engine_Server.dll+0x6C2D6\n", patchLen);

    // Safety: byte 0 must look like a function prologue
    static const uint8_t kOk[] = { 0x55, 0x53, 0x56, 0x57, 0x81, 0x83, 0x8B, 0x6A };
    bool valid = false;
    for (uint8_t b : kOk) if (target[0] == b) { valid = true; break; }
    if (!valid) {
        LogLine("[PROBE] Unexpected start byte 0x%02X — hook skipped\n", target[0]);
        return;
    }

    // Trampoline: copy original patchLen bytes, then JMP back to target+patchLen
    g_COWTrampoline = (uint8_t*)VirtualAlloc(nullptr, 32,
                          MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!g_COWTrampoline) { LogLine("[PROBE] VirtualAlloc failed\n"); return; }

    memcpy(g_COWTrampoline, target, patchLen);
    g_COWTrampoline[patchLen] = 0xE9;
    int32_t backRel = (int32_t)((target + patchLen) - (g_COWTrampoline + patchLen + 5));
    memcpy(g_COWTrampoline + patchLen + 1, &backRel, 4);

    // Patch target: 5-byte JMP to thunk + NOPs to fill patchLen
    DWORD oldProt = 0;
    if (!VirtualProtect(target, patchLen, PAGE_EXECUTE_READWRITE, &oldProt)) {
        LogLine("[PROBE] VirtualProtect failed for target %p\n", (void*)target);
        VirtualFree(g_COWTrampoline, 0, MEM_RELEASE);
        g_COWTrampoline = nullptr;
        return;
    }
    target[0] = 0xE9;
    int32_t fwdRel = (int32_t)((uint8_t*)&CreateObjProbeThunk - (target + 5));
    memcpy(target + 1, &fwdRel, 4);
    memset(target + 5, 0x90, patchLen - 5);
    VirtualProtect(target, patchLen, oldProt, &oldProt);
    FlushInstructionCache(GetCurrentProcess(), target, patchLen);

    g_COWProbeInstalled = true;
    LogLine("[PROBE] CreateObject wrapper hooked @ Engine_Server.dll+0x6C2D6 (%p)\n",
            (void*)target);
}

static void InstallGameServerLogHook(HMODULE hGS) {
    if (!hGS) return;
    g_hGameServer = hGS;
    // GameServer.dll RVA 0x5FA20 is a stripped Release-build 1-byte `ret` with 15 bytes of 0xCC padding
    uint8_t* fn = (uint8_t*)hGS + 0x5FA20;
    if (fn[0] == 0xC3 && fn[1] == 0xCC) {
        DWORD oldProt = 0;
        if (VirtualProtect(fn, 5, PAGE_EXECUTE_READWRITE, &oldProt)) {
            int32_t rel = (int32_t)((uint8_t*)&HookedGameServerLog - (fn + 5));
            fn[0] = 0xE9;
            memcpy(fn + 1, &rel, 4);
            VirtualProtect(fn, 5, oldProt, &oldProt);
            FlushInstructionCache(GetCurrentProcess(), fn, 5);
            LogLine("[+] Installed GameServer.dll log hook at %p (RVA 0x5FA20)\n", (void*)fn);
        }
    }
    // Hook g_pLTServer->KickClient (+0x54) via GameServer.dll's g_pLTServer global (RVA 0x1E5AA8)
    uint8_t* pLTServer = *(uint8_t**)((uint8_t*)hGS + 0x1E5AA8);
    if (pLTServer) {
        KickClientFn* pSlot = (KickClientFn*)(pLTServer + 0x54);
        g_OrigKickClient = *pSlot;
        DWORD oldProt = 0;
        if (VirtualProtect(pSlot, sizeof(void*), PAGE_READWRITE, &oldProt)) {
            *pSlot = &HookedKickClient;
            VirtualProtect(pSlot, sizeof(void*), oldProt, &oldProt);
            LogLine("[+] Installed KickClient hook at %p (orig=%p)\n", (void*)pSlot, (void*)g_OrigKickClient);
        }
    }
    // Hook CClientData::GetModelRecord (RVA 0x4D020) and CClientData::GetNetClientData (RVA 0x4CFD0)
    static const uint8_t expectedGetMdl[6] = { 0x81, 0xEC, 0xDC, 0x00, 0x00, 0x00 };
    if (InstallDetour6((uint8_t*)hGS + 0x4D020, expectedGetMdl, (void*)&HookedGetModelRecord,
                       &g_GetModelRecordTrampoline, "CClientData::GetModelRecord (RVA 0x4D020)")) {
        g_OrigGetModelRecord = (GetModelRecordFn)g_GetModelRecordTrampoline;
    }
    static const uint8_t expectedGetNCD[6] = { 0x56, 0x57, 0x8B, 0x7C, 0x24, 0x0C };
    if (InstallDetour6((uint8_t*)hGS + 0x4CFD0, expectedGetNCD, (void*)&HookedGetNetClientData,
                       &g_GetNetClientDataTrampoline, "CClientData::GetNetClientData (RVA 0x4CFD0)")) {
        g_OrigGetNetClientData = (GetNetClientDataFn)g_GetNetClientDataTrampoline;
    }
    // Probe: find ILTServer::CreateObject slot (logs slot# on first player spawn)
    InstallCreateObjProbe(g_hEngine, hGS);
    // Secondary probe: hook slot 55 fn-ptr directly to log ObjectCreateStruct* args
    InstallSlot55ArgProbe(hGS);
}

// ServerAppHandler callback interface (LithTech Jupiter EX - no virtual destructor in slot 0!)
// Verified against Engine_Server.dll dsi_ConsolePrint (0x10087502: call [vt+4]):
//   [0] (+0x00) ShellMessageFn(void* pMsg)
//   [1] (+0x04) ConsoleOutputFn(const char* pMsg)
//   [2] (+0x08) OutOfMemory()
//   [3] (+0x0C) ProcessPacket(void* pMsg, uint8_t senderAddr[4], uint16_t senderPort)
class ServerAppHandler {
public:
    virtual LTRESULT ShellMessageFn(void* pMsg) {
        (void)pMsg;
        return 0;
    }
    virtual LTRESULT ConsoleOutputFn(const char* pMsg) {
        if (!pMsg) return 0;
        // ---------------------------------------------------------------------
        // Filter "LoadObjects - Server is missing class <name>" messages.
        //
        // RE finding (see notes/d187-missing-classes-gearitem-ctfflag-controlpoint.md):
        //   GameServer.dll (ObjectDLLSetup @ RVA 0x5B9C0) registers exactly
        //   133 server-side object classes via a static linked list anchored
        //   at 0x101F056C. The following 5 class symbols appear inside shipped
        //   .World00p files but were NEVER compiled into this D187/S2 Rebirth
        //   build of GameServer.dll (they live in ClientFx.dll / GameClient.dll
        //   only, or were stripped entirely):
        //     - Controller    (singleton DEdit director; present in all 22 worlds)
        //     - GearItem      (DeadWood1 only - 16 refs)
        //     - CTFFlag       (DeadWood1 only -  4 refs)
        //     - CTFFlagBase   (DeadWood1 only -  4 refs)
        //     - ControlPoint  (DeadWood1 only - 10 refs)
        //
        //   Engine_Server.dll CServerMgr::LoadObjects (@ 0x1006027E) treats a
        //   NULL ClassDef as a WARNING, not a fatal error: the object is simply
        //   skipped. We support TDM/BOMB/ELIMINATION only; none of these modes
        //   consume CTF/DOM/Gear classes, so the ONLY runtime effect is:
        //     - DeadWood1 loses its CTF/DOM gameplay props (safe for TDM).
        //     - Controller orphan entity never spawns (no observed impact).
        //
        // Policy:
        //   - Downgrade the 5 known-absent classes to [EXPECTED] (one-shot per class).
        //   - Any OTHER missing-class name is a real bug and stays as [WARN].
        // ---------------------------------------------------------------------
        const char* pNeedle = strstr(pMsg, "is missing class");
        if (pNeedle) {
            // Extract the class name (last whitespace-separated token, strip quotes)
            const char* pName = pNeedle + strlen("is missing class");
            while (*pName == ' ' || *pName == '\t' || *pName == '\'') ++pName;
            char cls[64] = {0};
            size_t i = 0;
            while (*pName && *pName != '\'' && *pName != '\n' && *pName != '\r' && i < sizeof(cls) - 1) {
                cls[i++] = *pName++;
            }
            // Trim trailing spaces/punct
            while (i > 0 && (cls[i-1] == ' ' || cls[i-1] == '\t')) cls[--i] = 0;

            static const char* kExpected[] = {
                "Controller", "GearItem", "CTFFlag", "CTFFlagBase", "ControlPoint"
            };
            bool expected = false;
            for (const char* e : kExpected) {
                if (strcmp(cls, e) == 0) { expected = true; break; }
            }
            // One-shot per class to keep the log clean during world load
            static char s_seen[16][64] = {{0}};
            static int  s_nSeen = 0;
            bool firstTime = true;
            for (int k = 0; k < s_nSeen; ++k) {
                if (strcmp(s_seen[k], cls) == 0) { firstTime = false; break; }
            }
            if (firstTime && s_nSeen < 16) {
                strncpy(s_seen[s_nSeen++], cls, sizeof(s_seen[0]) - 1);
            }
            if (firstTime) {
                LogLine("[Engine][%s] %s (class='%s' not registered by GameServer.dll ObjectDLLSetup)\n",
                        expected ? "EXPECTED" : "WARN", pMsg, cls);
            }
            // Silently drop subsequent duplicates of the same class
            return 0;
        }
        LogLine("[Engine] %s\n", pMsg);
        return 0;
    }
    virtual LTRESULT OutOfMemory() {
        LogLine("[Engine][ERR] Out of memory!\n");
        return 0;
    }
    virtual LTRESULT ProcessPacket(void* pMsg, uint8_t senderAddr[4], uint16_t senderPort) {
        LogLine("[Engine][PKT] Unconnected packet from %u.%u.%u.%u:%u\n",
                senderAddr[0], senderAddr[1], senderAddr[2], senderAddr[3], (unsigned)senderPort);
        (void)pMsg;
        return 0;
    }
};

// Exact 28-slot vtable verified from Engine_Server.dll (0x10158bcc)
class ServerInterface {
public:
    virtual LTRESULT SetAppHandler(ServerAppHandler* pHandler) = 0;                         // [ 0] ret 4
    virtual bool     ParseCommandLine(int argc, const char** argv) = 0;                     // [ 1] ret 8
    virtual LTRESULT LoadConfigFile(const char* pFilename) = 0;                             // [ 2] ret 4
    virtual LTRESULT SaveConfigFile(const char* pFilename) = 0;                             // [ 3] ret 4
    virtual LTRESULT SendToServerShell(void* pMsg) = 0;                                     // [ 4] ret 4
    virtual bool     AddResources(const char** pResources, uint32_t nResources) = 0;        // [ 5] ret 8
    virtual bool     SetGameInfo(void* pData, uint32_t dataLen) = 0;                        // [ 6] ret 8
    virtual bool     LoadBinaries() = 0;                                                    // [ 7] ret 0
    virtual void*    Slot08(void* a) = 0;                                                   // [ 8] ret 4
    virtual void     Slot09(void* a) = 0;                                                   // [ 9] ret 4
    virtual bool     StartWorld(StartGameRequest* pRequest) = 0;                            // [10] ret 4
    virtual int      GetNumClients() = 0;                                                   // [11] ret 0
    virtual bool     Slot12(void* a, void* b, void* c) = 0;                                 // [12] ret 0xc
    virtual bool     Slot13(void* a, void* b, void* c) = 0;                                 // [13] ret 0xc
    virtual bool     Slot14(void* a, void* b) = 0;                                          // [14] ret 8
    virtual bool     Slot15(void* a) = 0;                                                   // [15] ret 4
    virtual bool     GetClientPing(uint32_t nClientId, float& ping) = 0;                    // [16] ret 8
    virtual bool     GetClientAddr(uint32_t nClientId, uint8_t pAddr[4], uint16_t* pPort) = 0; // [17] ret 0xc
    virtual bool     Slot18(void* a, void* b) = 0;                                          // [18] ret 8
    virtual bool     Update(long flags) = 0;                                                // [19] ret 4
    virtual bool     InitNetworking(const char* sDrivers, uint32_t dwFlags) = 0;            // [20] ret 8
    virtual bool     GetServiceList(NetService*& pListHead) = 0;                            // [21] ret 4
    virtual bool     FreeServiceList(NetService* pListHead) = 0;                            // [22] ret 4
    virtual bool     SelectService(HNETSERVICE hNetService) = 0;                            // [23] ret 4
    virtual bool     Slot24(void* a) = 0;                                                   // [24] ret 4 (stub +0x38)
    virtual bool     HostGame(NetHost* pHost) = 0;                                          // [25] ret 4 (CUDPDriver::HostSession +0x30)
    virtual bool     GetTcpIpAddress(char* sAddress, uint32_t dwBufferSize, uint16_t& hostPort) = 0; // [26] ret 0xc
    virtual LTRESULT SendTo(const void* pData, uint32_t len, const char* sAddr, uint32_t port) = 0;  // [27] ret 0xc
};

typedef int  (__cdecl* CreateServerFn)(int version, const LTGUID& appGuid, ServerInterface** ppServer);
typedef void (__cdecl* DeleteServerFn)();

static volatile bool g_Running = true;

static BOOL WINAPI ConsoleCtrlHandler(DWORD ctrlType) {
    if (ctrlType == CTRL_C_EVENT || ctrlType == CTRL_BREAK_EVENT || ctrlType == CTRL_CLOSE_EVENT) {
        g_Running = false;
        return TRUE;
    }
    return FALSE;
}

int main(int argc, char** argv) {
    // --- CLI argument defaults ---
    const char* mapName    = "Arrival";      // --map <mapname>  (stem only, no path/ext)
    uint16_t    port       = 27888;          // --port <port>
    uint32_t    maxPlayers = 16;             // --maxplayers <N>
    GameMode    gameMode   = MODE_TDM;       // --mode tdm|bomb|elimination
    int         maxSeconds = 0;             // --timeout <s> (0 = run until Ctrl+C)
    // Legacy --world <full path> still accepted for backward compatibility
    const char* worldOverride = nullptr;

    for (int i = 1; i < argc; ++i) {
        if (strcmp(argv[i], "--map") == 0 && i + 1 < argc) {
            mapName = argv[++i];
        } else if (strcmp(argv[i], "--world") == 0 && i + 1 < argc) {
            worldOverride = argv[++i]; // backward-compat: full path override
        } else if (strcmp(argv[i], "--port") == 0 && i + 1 < argc) {
            port = (uint16_t)atoi(argv[++i]);
        } else if (strcmp(argv[i], "--maxplayers") == 0 && i + 1 < argc) {
            uint32_t n = (uint32_t)atoi(argv[++i]);
            if (n >= 2 && n <= 32) maxPlayers = n;
        } else if (strcmp(argv[i], "--mode") == 0 && i + 1 < argc) {
            const char* m = argv[++i];
            if (_stricmp(m, "bomb") == 0 || _stricmp(m, "demolition") == 0)
                gameMode = MODE_BOMB;
            else if (_stricmp(m, "elimination") == 0 || _stricmp(m, "practice") == 0)
                gameMode = MODE_ELIMINATION;
            else
                gameMode = MODE_TDM; // default for unrecognised values
        } else if (strcmp(argv[i], "--timeout") == 0 && i + 1 < argc) {
            maxSeconds = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--bots") == 0 && i + 1 < argc) {
            int n = atoi(argv[++i]);
            g_BotCount = (n >= 0 && n <= 15) ? n : 0;
        }
    }

    // Build the world path: Worlds\<mapName>.World00p
    char worldBuf[256];
    if (worldOverride) {
        strncpy(worldBuf, worldOverride, sizeof(worldBuf) - 1);
        worldBuf[sizeof(worldBuf) - 1] = '\0';
    } else {
        snprintf(worldBuf, sizeof(worldBuf), "Worlds\\%s.World00p", mapName);
    }
    const char* worldName = worldBuf;

    // --- Map file existence check (relative to executable directory) ---
    {
        // Resolve exe dir so the check works regardless of cwd
        char exePath[MAX_PATH] = {0};
        GetModuleFileNameA(nullptr, exePath, MAX_PATH);
        char* lastSlash = strrchr(exePath, '\\');
        if (lastSlash) *(lastSlash + 1) = '\0'; else exePath[0] = '\0';

        char fullWorldPath[MAX_PATH];
        char gameWorldPath[MAX_PATH];
        snprintf(fullWorldPath, sizeof(fullWorldPath), "%s%s", exePath, worldName);
        snprintf(gameWorldPath, sizeof(gameWorldPath), "%sGame\\%s", exePath, worldName);

        DWORD attr = GetFileAttributesA(fullWorldPath);
        DWORD attrGame = GetFileAttributesA(gameWorldPath);
        if (attr == INVALID_FILE_ATTRIBUTES && attrGame == INVALID_FILE_ATTRIBUTES) {
            fprintf(stderr, "[-] Map file not found: %s (or %s)\n", fullWorldPath, gameWorldPath);
            fprintf(stderr, "    Available maps live in <client-rebirth>\\Game\\Worlds\\\n");
            fprintf(stderr, "    Pass --map <stem> e.g. --map twoway\n");
            return 10;
        }
    }

    SetConsoleCtrlHandler(ConsoleCtrlHandler, TRUE);
    g_LogFile = fopen("..\\traffic\\server_host.log", "w");

    LogLine("=====================================================================\n");
    LogLine("  District 187: Sin Streets - Native LithTech Dedicated Server Host\n");
    LogLine("  World: %s | Port: %u | MaxPlayers: %u | Mode: %d\n",
            worldName, (unsigned)port, (unsigned)maxPlayers, (int)gameMode);
    LogLine("=====================================================================\n");

    HMODULE hEngine = LoadLibraryA("Engine_Server.dll");
    if (!hEngine) {
        printf("[-] Failed to load Engine_Server.dll (GetLastError=%lu)\n", GetLastError());
        return 1;
    }
    printf("[+] Loaded Engine_Server.dll at %p\n", (void*)hEngine);

    auto pCreateServer = (CreateServerFn)GetProcAddress(hEngine, "CreateServer");
    auto pDeleteServer = (DeleteServerFn)GetProcAddress(hEngine, "DeleteServer");
    if (!pCreateServer || !pDeleteServer) {
        printf("[-] Missing CreateServer/DeleteServer exports\n");
        FreeLibrary(hEngine);
        return 2;
    }

    // Authentic District 187 / S2 Online LTGUID (extracted from TheRaw.exe CNetMgr+0x28):
    // {DF560590-D918-4A51-9CB1-38EBBE3879AD}
    LTGUID appGuid = { 0xDF560590, 0xD918, 0x4A51, { 0x9C, 0xB1, 0x38, 0xEB, 0xBE, 0x38, 0x79, 0xAD } };
    ServerInterface* pServer = nullptr;
    int status = pCreateServer(SI_VERSION, appGuid, &pServer);
    printf("[+] CreateServer(SI_VERSION=%d) -> status=%d, pServer=%p\n", SI_VERSION, status, (void*)pServer);
    fflush(stdout);
    if (status != 0 || !pServer) {
        printf("[-] CreateServer failed!\n");
        FreeLibrary(hEngine);
        return 3;
    }

    ServerAppHandler appHandler;
    LTRESULT res = pServer->SetAppHandler(&appHandler);
    LogLine("[+] SetAppHandler -> %u\n", res);

    // Enable Engine_Server.dll NetDebugOut (+0x17EDF4 / +0x17EDF0) and CUDPDriver::Disconnect log (+0x17EDC8)
    *(int32_t*)((uint8_t*)hEngine + 0x17EDF4) = 5;
    *(int32_t*)((uint8_t*)hEngine + 0x17EDF0) = 1;
    *(int32_t*)((uint8_t*)hEngine + 0x17EDC8) = 1;
    InstallEngineHooks(hEngine);

    // 1. Parse minimal command line (leave default +serverdll = GameServer.dll inside Game\)
    // Enable DebugLevel 6 so Engine_Server.dll logs sm_WriteModelFiles and world events to ConsoleOutputFn
    const char* engineArgs[] = {
        "TheRawServer.exe",
        "-arch", "game",
        "-archcfg", "Default.archcfg",
        "+DebugLevel", "6"
    };
    bool okCmd = pServer->ParseCommandLine(7, engineArgs);
    LogLine("[+] ParseCommandLine -> %s\n", okCmd ? "OK" : "FAIL");

    // 2. Add resource paths (match Default.archcfg 1:1 with TheRaw.exe!)
    const char* resources[] = {
        "Game",
        "Game\\Game.Res00",
        "Game\\Update_1.Res00",
        "Game\\Update_2.Res00",
        "Game\\HD1.Res00",
        "Game\\HD2.Res00",
        "Game\\HD3.Res00",
        "Game\\HD4.Res00",
        "Game\\HD5.Res00",
        "Game\\HD6.Res00",
        "Game\\CustomMod_PTBR.Res00"
    };
    bool okRes = pServer->AddResources(resources, 11);
    LogLine("[+] AddResources (11 archives) -> %s\n", okRes ? "OK" : "FAIL");

    // 3. Init Networking (UDP) & HostGame BEFORE LoadBinaries!
    // (CGameServerShell::OnServerInitialized checks GetTcpIpAddress and internet driver m_Socket)
    bool okNet = pServer->InitNetworking(nullptr, 0);
    LogLine("[+] InitNetworking -> %s\n", okNet ? "OK" : "FAIL");

    NetService* pServices = nullptr;
    bool okSvc = pServer->GetServiceList(pServices);
    LogLine("[+] GetServiceList -> %s (head=%p)\n", okSvc ? "OK" : "FAIL", (void*)pServices);
    HNETSERVICE hSelected = nullptr;
    for (NetService* cur = pServices; cur != nullptr; cur = cur->m_pNext) {
        LogLine("    Service: handle=%p flags=0x%X name='%s'\n", cur->m_handle, cur->m_dwFlags, cur->m_sName);
        if (!hSelected) hSelected = cur->m_handle;
    }

    if (hSelected) {
        bool okSel = pServer->SelectService(hSelected);
        LogLine("[+] SelectService(%p) -> %s\n", hSelected, okSel ? "OK" : "FAIL");
        pServer->FreeServiceList(pServices);
    }

    // 4. HostGame on UDP port
    NetHost hostInfo;
    memset(&hostInfo, 0, sizeof(hostInfo));
    hostInfo.m_Port = port;
    wcsncpy(hostInfo.m_sBindAddr, L"0.0.0.0", 0x21);
    hostInfo.m_dwMaxConnections = maxPlayers;
    wcsncpy(hostInfo.m_sName, L"District 187 Local Dedicated", 0xFFF);
    bool okHost = pServer->HostGame(&hostInfo);
    LogLine("[+] HostGame(port=%u) -> %s (WSAGetLastError=%d)\n",
            (unsigned)port, okHost ? "OK" : "FAIL", WSAGetLastError());
    if (!okHost) {
        LogLine("[-] HostGame FAILED — UDP port %u may be in use by d187_dedicated_gateway.py or another instance.\n"
                "    Kill that process first (taskkill /F /IM python.exe or /IM TheRawServer.exe).\n", (unsigned)port);
        pDeleteServer();
        FreeLibrary(hEngine);
        return 5;
    }

    char ipBuf[64] = {0};
    uint16_t boundPort = 0;
    if (pServer->GetTcpIpAddress(ipBuf, sizeof(ipBuf), boundPort)) {
        LogLine("[+] Bound UDP endpoint: %s:%u\n", ipBuf, (unsigned)boundPort);
    }

    // 5. SetGameInfo with VC10-safe ServerGameOptions* (required by CGameServerShell::OnServerInitialized)
    static ServerGameOptions g_GameOpts;
    memset(&g_GameOpts, 0, sizeof(g_GameOpts));
    for (int i = 0; i < 6; ++i) g_GameOpts.s[i].res = 15;
    // Store game mode in fieldA8 (+0xA8): matches SN_Info payload[6] mode byte
    // (2=TDM, 3=Demolition/Bomb, 6=Practice/Elimination)
    g_GameOpts.fieldA8 = (uint32_t)gameMode;
    ServerGameOptions* pOpts = &g_GameOpts;
    bool okInfo = pServer->SetGameInfo(&pOpts, sizeof(pOpts));
    LogLine("[+] SetGameInfo(&pOpts) -> %s\n", okInfo ? "OK" : "FAIL");

    // 6. Load GameServer.dll
    bool okBin = pServer->LoadBinaries();
    HMODULE hGS = GetModuleHandleA("GameServer.dll");
    LogLine("[+] LoadBinaries (GameServer.dll) -> %s (hMod=%p, status=0x%X)\n",
           okBin ? "OK" : "FAIL", (void*)hGS, g_GameOpts.status);
    InstallGameServerLogHook(hGS);

    if (!okBin) {
        LogLine("[-] Skipping StartWorld because GameServer.dll did not load.\n");
        pDeleteServer();
        FreeLibrary(hEngine);
        return 4;
    }

    // 6a. Configure GameServer.dll m_sCurLevel (without .World00p extension,
    //     matching GameClient.dll @ 0x10406070 _splitpath comparison -> fixes "Missing LoadingImage String")
    //     NOTE: m_bStandalone is set AFTER StartWorld (singleton only exists post-OnServerInitialized).
    if (hGS) {
        char curLevelNoExt[128] = {0};
        strncpy(curLevelNoExt, worldName, sizeof(curLevelNoExt) - 1);
        char* dot = strrchr(curLevelNoExt, '.');
        if (dot && _stricmp(dot, ".World00p") == 0) *dot = '\0';

        void* pGSShell = *(void**)((uint8_t*)hGS + 0x1E57AC);
        if (pGSShell) {
            typedef void (__thiscall* SetCurLevelFn)(void*, const char*);
            SetCurLevelFn pSetCurLevel = (SetCurLevelFn)((uint8_t*)hGS + 0x55D80);
            pSetCurLevel(pGSShell, curLevelNoExt);
            LogLine("[+] CGameServerShell::SetCurLevel('%s') -> OK\n", curLevelNoExt);

            // Hook CGameServerShell::OnClientEnterWorld (vtable slot 5) to trigger native CPlayerObj::Respawn()
            void** vtbl = *(void***)pGSShell;
            if (vtbl) {
                DWORD oldProt = 0;
                if (VirtualProtect(&vtbl[5], sizeof(void*), PAGE_EXECUTE_READWRITE, &oldProt)) {
                    g_OrigOnClientEnterWorld = (OnClientEnterWorldFn)vtbl[5];
                    vtbl[5] = (void*)&HookedOnClientEnterWorld;
                    VirtualProtect(&vtbl[5], sizeof(void*), oldProt, &oldProt);
                    LogLine("[+] Installed OnClientEnterWorld hook (slot 5, orig=%p)\n", (void*)g_OrigOnClientEnterWorld);
                }
                if (VirtualProtect(&vtbl[15], sizeof(void*), PAGE_EXECUTE_READWRITE, &oldProt)) {
                    g_OrigOnAddClient = (OnAddClientFn)vtbl[15];
                    vtbl[15] = (void*)&HookedOnAddClient;
                    VirtualProtect(&vtbl[15], sizeof(void*), oldProt, &oldProt);
                    LogLine("[+] Installed OnAddClient hook (slot 15, orig=%p)\n", (void*)g_OrigOnAddClient);
                }
            }
        }
    }

    // 6b. StartWorld
    StartGameRequest req;
    memset(&req, 0, sizeof(req));
    req.m_Type = 3; // STARTGAME_HOST
    strncpy(req.m_WorldName, worldName, sizeof(req.m_WorldName) - 1);
    // Engine_Server.dll CLTServerInterface::StartWorld @ 0x10062259 calls
    // CServerMgr::SetGameInfo(req->m_pGameInfo, req->m_GameInfoLen) (0x100689CF),
    // which frees and clears the previous m_pGameInfo if these fields are NULL/0.
    req.m_pGameInfo = &pOpts;
    req.m_GameInfoLen = sizeof(pOpts);
    bool okWorld = pServer->StartWorld(&req);
    LogLine("[+] StartWorld('%s') -> OK? %s\n", worldName, okWorld ? "OK" : "FAIL");

    // 6c. Post-StartWorld patches (singleton GameServerNetMgr now exists after OnServerInitialized):
    //     1. Set m_bStandalone=1 so MID 0x69 / post-death respawn never routes to TCP 0x230103.
    //     2. Boot in CServerMissionMgr state 1 (Waiting); advance to 3/4 on player entry.
    if (okWorld && hGS) {
        typedef void* (__cdecl* GetNetMgrFn)();
        GetNetMgrFn pGetNetMgr = (GetNetMgrFn)((uint8_t*)hGS + 0x334D0);
        uint8_t* pNetMgr = (uint8_t*)pGetNetMgr();
        if (pNetMgr) {
            pNetMgr[0x6C] = 1;
            LogLine("[+] GameServerNetMgr::m_bStandalone = 1 (pNetMgr=%p)\n", (void*)pNetMgr);
        } else {
            // Fallback: write directly via static singleton pointer at hGS+0x1E4078
            uint8_t* pNetMgrDirect = *(uint8_t**)((uint8_t*)hGS + 0x1E4078);
            if (pNetMgrDirect) {
                pNetMgrDirect[0x6C] = 1;
                LogLine("[+] GameServerNetMgr::m_bStandalone = 1 (direct, pNetMgr=%p)\n", (void*)pNetMgrDirect);
            } else {
                LogLine("[-] WARNING: GameServerNetMgr singleton is NULL; re-spawn after death will route to TCP 0x230103!\n");
            }
        }

        void* pMissionMgr = *(void**)((uint8_t*)hGS + 0x1F1D80);
        if (pMissionMgr) {
            typedef void (__thiscall* SetMissionStateFn)(void*, uint32_t, uint8_t);
            SetMissionStateFn pSetMissionState = (SetMissionStateFn)((uint8_t*)hGS + 0xDEAA0);
            pSetMissionState(pMissionMgr, 1, 1);
            LogLine("[+] CServerMissionMgr::SetMissionState(1 [WAITING], true) -> OK (pMissionMgr=%p)\n", pMissionMgr);
        }
    }

    // 7. Main server update loop
    LogLine("[*] Entering server tick loop (timeout=%ds)...\n", maxSeconds);
    DWORD startTick = GetTickCount();
    int ticks = 0;
    int lastClients = -1;
    while (g_Running) {
        pServer->Update(0);
        int curClients = pServer->GetNumClients();
        if (curClients != lastClients) {
            LogLine("[*] Active UDP Clients: %d (tick=%d)\n", curClients, ticks);
            if (curClients == 0) {
                g_LastPlayerObj = nullptr;
                g_RespawnDelayTicks = -1;
                g_LastPlayerState = 255;
            }
            lastClients = curClients;
        }
        if (g_LastPlayerObj && g_RespawnDelayTicks > 0) {
            g_RespawnDelayTicks--;
            if (g_RespawnDelayTicks == 0) {
                uint8_t* pPlr = (uint8_t*)g_LastPlayerObj;
                if (hGS) {
                    // 1. Ensure valid operator m_hModel (+0x100) and fallback loadout slots (+0x80..+0x8C)
                    if (*(void**)(pPlr + 0x100) == nullptr) {
                        void* hMdl = SelectFallbackPlayerModel(hGS);
                        if (hMdl) {
                            typedef void (__thiscall* SetModelFn)(void*, void*);
                            ((SetModelFn)((uint8_t*)hGS + 0x176B0))(pPlr, hMdl);
                            LogLine("[+] Assigned fallback operator m_hModel=%p on Respawn\n", hMdl);
                        }
                    }
                    EnsureClientFallbackLoadout(hGS, *(void**)(pPlr + 0x7D8));

                    // 2.5 Ensure StartPointMgr (+0x5A590) selects a spawn group key (+0x24) that has StartPoints for desiredTeam,
                    //     and assign CPlayerObj::SetTeamID(desiredTeam) (+0x75E20).
                    ActiveLoadoutIPC ipcResp = LoadActiveLoadoutIPC();
                    uint8_t desiredTeam = (ipcResp.team == 1) ? 1 : 0;
                    uint8_t spawnTeam   = desiredTeam;

                    typedef uint8_t* (__cdecl* GetStartPointMgrFn)();
                    auto pGetSPM = (GetStartPointMgrFn)((uint8_t*)hGS + 0x5A590);
                    uint8_t* pSPM = pGetSPM();
                    if (pSPM) {
                        uint8_t* pHead   = *(uint8_t**)(pSPM + 0x18);
                        uint32_t spmSize = *(uint32_t*)(pSPM + 0x1C);
                        int32_t  curKey  = *(int32_t*)(pSPM + 0x24);
                        if (spmSize > 0 && pHead) {
                            int32_t bestKey = curKey;
                            bool foundExactTeam = false;
                            int32_t fallbackKey = curKey;
                            uint8_t fallbackTeam = desiredTeam;
                            bool foundAny = false;

                            // In-order traversal of VC10 std::map<int32_t, std::vector<StartPoint>> (_Left=+0, _Parent=+4, _Right=+8, _Isnil=+0x21)
                            uint8_t* cur = *(uint8_t**)(pHead + 0x00);
                            uint32_t guard = 0;
                            while (cur && cur != pHead && cur[0x21] == 0 && guard++ < 64) {
                                int32_t k = *(int32_t*)(cur + 0x0C);
                                uint8_t* vBeg = *(uint8_t**)(cur + 0x10);
                                uint8_t* vEnd = *(uint8_t**)(cur + 0x14);
                                for (uint8_t* sp = vBeg; sp && sp + 0x68 <= vEnd; sp += 0x68) {
                                    if (sp[0x63] == 1) continue; // skip special objective-only markers
                                    if (!foundAny) {
                                        foundAny = true;
                                        fallbackKey = k;
                                        fallbackTeam = sp[0x60];
                                    }
                                    if (sp[0x60] == desiredTeam) {
                                        bestKey = k;
                                        foundExactTeam = true;
                                        break;
                                    }
                                }
                                if (foundExactTeam) break;
                                // Advance to in-order successor
                                uint8_t* r = *(uint8_t**)(cur + 0x08);
                                if (r && r[0x21] == 0) {
                                    cur = r;
                                    while (cur[0x21] == 0 && *(uint8_t**)(cur + 0x00) && (*(uint8_t**)(cur + 0x00))[0x21] == 0) {
                                        cur = *(uint8_t**)(cur + 0x00);
                                    }
                                } else {
                                    uint8_t* p = *(uint8_t**)(cur + 0x04);
                                    while (p && p[0x21] == 0 && cur == *(uint8_t**)(p + 0x08)) {
                                        cur = p;
                                        p = *(uint8_t**)(p + 0x04);
                                    }
                                    cur = p;
                                }
                            }

                            if (foundExactTeam) {
                                *(int32_t*)(pSPM + 0x24) = bestKey;
                                LogLine("[+] StartPointMgr: mapSize=%u, activeKey %d -> %d (exact team=%u)\n",
                                        spmSize, curKey, bestKey, (unsigned)desiredTeam);
                            } else if (foundAny) {
                                *(int32_t*)(pSPM + 0x24) = fallbackKey;
                                spawnTeam = fallbackTeam;
                                LogLine("[+] StartPointMgr: mapSize=%u, activeKey %d -> %d (fallback spawnTeam=%u)\n",
                                        spmSize, curKey, fallbackKey, (unsigned)spawnTeam);
                            }
                        } else {
                            LogLine("[WARN] StartPointMgr empty! mapSize=%u curKey=%d\n", spmSize, curKey);
                        }
                    }
                    uint8_t costumeFaction = MatchTeamToCostumeFaction(desiredTeam);
                    if (pPlr[0x937] != spawnTeam || pPlr[0x53] != costumeFaction) {
                        pPlr[0x53] = costumeFaction; // 0=Police (Costume[0]), 1=Gangster (Costume[1])
                        typedef void (__thiscall* SetTeamIDFn)(void*, uint32_t, uint32_t, uint32_t);
                        auto pSetTeamID = (SetTeamIDFn)((uint8_t*)hGS + 0x75E20);
                        pSetTeamID(pPlr, spawnTeam, 0, 1);
                        pPlr[0x53] = costumeFaction;
                        LogLine("[+] Assigned CPlayerObj::SetTeamID(%u, costumeFaction=%u) -> m_nTeamId=%u\n",
                                (unsigned)spawnTeam, (unsigned)costumeFaction, (unsigned)pPlr[0x937]);
                    }

                    // 3. Advance mission to state 4 (IN_PLAY) -> hides "Connected. Starting game." and unlocks WASD/fire!
                    void* pMissionMgr = *(void**)((uint8_t*)hGS + 0x1F1D80);
                    if (pMissionMgr) {
                        typedef void (__thiscall* SetMissionStateFn)(void*, uint32_t, uint8_t);
                        auto pSetMissionState = (SetMissionStateFn)((uint8_t*)hGS + 0xDEAA0);
                        pSetMissionState(pMissionMgr, 4, 1);
                    }
                }

                // 4. Trigger native CPlayerObj::Respawn() (ResetHealth + AddDefaultWeapons + MID 0x67 + Teleport)
                pPlr[0x934] = 1; // m_bClientLoaded = true
                pPlr[0x935] = 1; // m_bReadyToRespawn = true
                LogLine("[+] Triggered SetMissionState(4 [IN_PLAY]) + native CPlayerObj::Respawn() on %p\n", g_LastPlayerObj);

                // 5. Spawn PvE bots after real player is in-world
                if (g_BotCount > 0 && !g_BotSpawnDone)
                    SpawnBots(hGS);
            }
        }
        if (g_LastPlayerObj && g_RespawnDelayTicks == 0 && ticks % 300 == 0 && hGS) {
            uint8_t* pPlr = (uint8_t*)g_LastPlayerObj;
            void* hObj = *(void**)(pPlr + 0x08);
            void* pLTS = *(void**)((uint8_t*)hGS + 0x1E5AA8);
            if (hObj && pLTS) {
                float pos[3] = {0, 0, 0};
                typedef LTRESULT (__thiscall* GetObjectPosFn)(void*, void*, float*);
                auto pGetPos = (GetObjectPosFn)((*(void***)pLTS)[0x20 / 4]);
                pGetPos(pLTS, hObj, pos);
                LogLine("[Pos] player pos=(%.1f, %.1f, %.1f) state=%u team=%u\n",
                        pos[0], pos[1], pos[2], (unsigned)pPlr[0x7BC], (unsigned)pPlr[0x937]);
            }
        }
        // Kill/death detection: watch m_eState (+0x7BC) AFTER initial spawn fires.
        // Server enum: 0=PS_ALIVE, 4=PS_DEAD. Any non-zero after PS_ALIVE = death.
        if (g_LastPlayerObj && g_RespawnDelayTicks == 0) {
            uint8_t* pPlr = (uint8_t*)g_LastPlayerObj;
            uint8_t curState = pPlr[0x7BC];
            if (g_LastPlayerState == 0 && curState != 0) {
                g_KillCount++;
                LogLine("[+] Death: m_eState %u->%u, kill#%d\n",
                        (unsigned)g_LastPlayerState, (unsigned)curState, g_KillCount);
                // IPC -> mock server broadcasts 0x230124 SN_Kill to client
                FILE* fKill = fopen("..\\traffic\\kill_events.json", "a");
                if (fKill) {
                    fprintf(fKill,
                        "{\"killer_uid\":9999,\"victim_uid\":1001,\"weapon_id\":1,\"headshot\":0,\"kill_num\":%d}\n",
                        g_KillCount);
                    fclose(fKill);
                }
                if (g_KillCount >= KILL_LIMIT) {
                    LogLine("[+] Kill limit %d reached — signalling round_end\n", KILL_LIMIT);
                    FILE* fEnd = fopen("..\\traffic\\kill_events.json", "a");
                    if (fEnd) {
                        fprintf(fEnd,
                            "{\"round_end\":true,\"winner_team\":1,\"kills\":%d}\n",
                            g_KillCount);
                        fclose(fEnd);
                    }
                    g_KillCount = 0;
                    // Return to Waiting state so client can re-enter for next round
                    void* pMgr = hGS ? *(void**)((uint8_t*)hGS + 0x1F1D80) : nullptr;
                    if (pMgr) {
                        typedef void (__thiscall* SetMissionStateFn)(void*, uint32_t, uint8_t);
                        auto pSMS = (SetMissionStateFn)((uint8_t*)hGS + 0xDEAA0);
                        pSMS(pMgr, 1, 1);
                        LogLine("[+] SetMissionState(1 [WAITING]) for next round\n");
                    }
                }
            }
            g_LastPlayerState = curState;
        }

        ticks++;
        Sleep(16); // ~60Hz
        if (maxSeconds > 0 && (int)((GetTickCount() - startTick) / 1000) >= maxSeconds) {
            LogLine("[*] Timeout reached (%ds, %d ticks). Shutting down cleanly...\n", maxSeconds, ticks);
            break;
        }
    }

    pDeleteServer();
    FreeLibrary(hEngine);
    LogLine("[+] Server shut down gracefully.\n");
    if (g_LogFile) fclose(g_LogFile);
    return 0;
}
