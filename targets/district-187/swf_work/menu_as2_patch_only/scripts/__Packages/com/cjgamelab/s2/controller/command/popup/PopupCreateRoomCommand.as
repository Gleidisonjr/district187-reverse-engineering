class com.cjgamelab.s2.controller.command.popup.PopupCreateRoomCommand extends com.cjgamelab.s2.controller.command.popup.AbstractPopupCommand
{
   var clientCall;
   function PopupCreateRoomCommand()
   {
      super();
   }
   function getRequestName()
   {
      return com.cjgamelab.s2.view.popup.PopupRequest.POPUP_CREATE_ROOM_DIALOG;
   }
   function saveHandler(event)
   {
      var _loc2_ = event.data;
      var _loc3_ = [_loc2_.name,_loc2_.pass,_loc2_.map,_loc2_.mode,_loc2_.type,_loc2_.player,_loc2_.clanMode,_loc2_.practice,_loc2_.mercenary,_loc2_.gambleType,_loc2_.ticket,_loc2_.allocation];
      this.clientCall.createRoomConfirm(_loc3_);
   }
}
