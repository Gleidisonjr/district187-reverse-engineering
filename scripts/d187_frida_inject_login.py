#!/usr/bin/env python3
"""Injeta CQ_JoyGameLogin diretamente via WS2_32 do processo TheRaw.
Bypassa Scaleform/UI completamente — chama connect(127.0.0.1:12000) +
send(login packet) a partir de dentro do processo.

Uso: python scripts/d187_frida_inject_login.py <pid>
"""
import sys, frida, time

SCRIPT = r"""
function R(m,s){
    if(typeof Module.getExportByName==='function') return Module.getExportByName(m,s);
    const x=Process.getModuleByName(m);
    return x.getExportByName?x.getExportByName(s):x.findExportByName(s);
}

const WSAStartup = new NativeFunction(R('ws2_32.dll','WSAStartup'),'int',['uint16','pointer']);
const socket = new NativeFunction(R('ws2_32.dll','socket'),'uint32',['int','int','int']);
const connect = new NativeFunction(R('ws2_32.dll','connect'),'int',['uint32','pointer','int']);
const send_ = new NativeFunction(R('ws2_32.dll','send'),'int',['uint32','pointer','int','int']);
const recv_ = new NativeFunction(R('ws2_32.dll','recv'),'int',['uint32','pointer','int','int']);
const closesocket = new NativeFunction(R('ws2_32.dll','closesocket'),'int',['uint32']);
const htons = new NativeFunction(R('ws2_32.dll','htons'),'uint16',['uint16']);

rpc.exports = {
    testConnect: function() {
        // Init WSA
        const wsa = Memory.alloc(0x400);
        const rc = WSAStartup(0x202, wsa);

        const sock = socket(2, 1, 6);  // AF_INET, SOCK_STREAM, TCP
        if (sock === 0xFFFFFFFF) return {ok: false, err: 'socket failed'};

        // sockaddr_in for 127.0.0.1:12000
        const addr = Memory.alloc(16);
        addr.writeU16(2);                     // AF_INET
        addr.add(2).writeU8(0x2E); addr.add(3).writeU8(0xE0); // port 12000 BE
        addr.add(4).writeU8(127); addr.add(5).writeU8(0);
        addr.add(6).writeU8(0); addr.add(7).writeU8(1);

        const connRc = connect(sock, addr, 16);
        if (connRc !== 0) {
            closesocket(sock);
            return {ok: false, err: 'connect failed'};
        }

        // Send a test handshake: CQ_HandshakeRequest 0x20080
        // Hermit expects encrypted header; this is uncrypted so will likely
        // be rejected — but at least Hermit log will show "Client connected"
        // from a DIFFERENT port (confirming the game's networking works).
        const hs = Memory.alloc(20);
        for (let i = 0; i < 20; i++) hs.add(i).writeU8(0);
        hs.writeU8(0x00);  // dummy payload
        const sendRc = send_(sock, hs, 20, 0);

        // Wait briefly for reply
        const resp = Memory.alloc(256);
        const recvRc = recv_(sock, resp, 256, 0);

        closesocket(sock);
        return {ok: true, connect: connRc, send: sendRc, recv: recvRc};
    }
};
"""

pid = int(sys.argv[1])
s = frida.attach(pid)
sc = s.create_script(SCRIPT)
sc.load()
r = sc.exports_sync.test_connect()
print(f'result: {r}')
s.detach()
