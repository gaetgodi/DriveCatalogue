NB. Scan UI only. Python supplies connected volumes, destinations and bound plans.
cocurrent 'catalogueapp'
scanserial=:0
uilast=:_1
previewrequest=:_1
previewvalid=:0
previewnonce=:''
previewsignature=:''
pendingpreview=:''
destinationvalid=:0
lastdestination=:''
drive_rows=:0$a:
registry_rows=:0$a:
lastregistry=:''
lastui=:''
scan_catalogue_id=:''
pendingcatalogue=:''
scanrunning=:0
scancancelling=:0
activepreview=:''
baselinesource=:''
scanstarted=:_1
scanelapsed=:0
scanlastsecond=:_1
scanresultcatalogue=:''
jget=:4 : '>x gethash_json y'
rowlabel=:3 : '''label'' jget y'
scanpath=:3 : 'tolower y rplc ''\'';''/'''
scantext=:4 :0
wd 'psel scanplan'
wd 'set ',x,' text *',y
)
scanfield=:3 :0
wd 'psel scanplan'
wd 'get ',y,' text'
)
NB. UI wall time from confirmed Start through the terminal status, including setup.
NB. Use the existing GUI poll; update only when the displayed whole second changes.
scanclock=:3 :0
if. (scanstarted<0)+.-.wdisparent 'scanplan' do. return. end.
seconds=.scanelapsed
if. scanrunning do. seconds=.0>.<.(6!:1'')-scanstarted end.
if. seconds=scanlastsecond do. return. end.
scanlastsecond=:seconds
'h m s'=.0 60 60 #: seconds
text=.((h<10)#'0'),(":h),':',(_2{.'0',":m),':',(_2{.'0',":s)
'elapsed' scantext 'Elapsed: ',text
)
scanitems=:4 :0
wd 'psel scanplan'
wd 'set ',x,' items ',;(DEL,each display each y),each DEL
)
NB. Fallback sessions have no service-state file and keep their accepted behavior.
scanserviceok=:3 :0
if. -.fexist SESSION,'/scan-service-state.json' do. 1 return. end.
info=.dec_json fread SESSION,'/scan-service-state.json'
'running'-:'status' jget info
)
scanrequest=:3 :0
if. -.scanserviceok'' do.
 'status' settext 'Scan / Refresh helper unavailable. Browsing remains available; see scan-service.log in the private session.'
 if. wdisparent 'scanplan' do.
  'progress' scantext 'The Python scanner helper could not run. Check DRIVE_CATALOGUE_PYTHON and restart the application. See scan-service.log in the private session.'
  wd 'set prepare enable 0;set confirm enable 0'
 end.
 _1 return.
end.
scanserial=:>:scanserial
name=.SESSION,'/scan-request-',":scanserial
packet=.y,('_encoding';'j-utf8-bytes')
(enc_json |:packet) fwrite name,'.json'
'ready' fwrite name,'.ready'
scanserial
)
remembercurrent=:3 :0
if. selectedkind=1 do.
 scanrequest (2 2)$'operation';'remember';'database';1{::>{.currentoption
end.
)
scaninputs=:3 :0
wd 'psel scanplan'
mode=.(0".wd 'get operation select'){::'new';'refresh'
target=.''
if. 0".wd 'get advanced value' do.
 target=.scanfield 'manual'
else.
 idx=.0".wd 'get connected select'
 if. (idx>:0)*.idx<#drive_rows do. target=.'root' jget >idx{drive_rows end.
end.
((5 2)$'mode';mode;'target';target;'database';(scanfield 'output');'catalogue_id';scan_catalogue_id;'identity_asserted';wd 'get identity value'),('baseline_source';baselinesource)
)
scaninvalidate=:3 :0
previewvalid=:0
previewnonce=:''
previewrequest=:_1
if. wdisparent 'scanplan' do.
 wd 'psel scanplan;set confirm enable 0;set confirm text "Preview Scan first"'
end.
)
scancontrols=:3 :0
wd 'psel scanplan'
for_control.;:'operation connected advanced manual sourcebrowse registered identity destination locate drives prepare identitydetails' do.
 wd 'set ',(>control),' enable ',":y
end.
wd 'set stop enable ',":scanrunning*.-.scancancelling
wd 'set close enable 1'
wd 'set confirm enable ',":y*.previewvalid*.-.scanrunning
if. y do.
 isnew=.0=0".wd 'get operation select'
 wd 'set manual enable ',wd 'get advanced value'
 wd 'set sourcebrowse enable ',wd 'get advanced value'
 for_control.;:'registered identity locate' do. wd 'set ',(>control),' enable ',":-.isnew end.
 wd 'set destination enable ',":isnew
 if. isnew do.
  'outputlabel' scantext 'Catalogue destination — choose a new filename for each baseline'
 else.
  'outputlabel' scantext 'Registered catalogue — fixed during Refresh; Browse is unavailable'
 end.
 scanready''
end.
)
NB. r8 (GUI-01). r7 created this dialog with JQt's `owner` flag, which is Qt::WindowModal: Windows then disables the
NB. whole main window, including its title bar, so it could not be moved to another monitor during a scan. Now the
NB. dialog is an ordinary window that the main window OWNS through Win32 (SetWindowLongPtr GWLP_HWNDPARENT): it
NB. always stays above the main window and minimises/restores with it, while the conflicting main-window controls are
NB. disabled explicitly (workcontrols) and closing the application during a scan is refused (catalogue_close).
NB. If ownership cannot be established and verified the r7 window-modal form is used instead.
MAINTITLE=:'Drive Catalogue ',(a.{~226 128 148),' JQt'
mainhwnd=:0
scanowned=:0
NB. HWND of the top-level window of THIS process with exactly this title (0 if none). Process-specific: another
NB. running copy of the application, with identical window titles, is never matched.
ownhwnd=:3 :0
mypid=.>{.'kernel32.dll GetCurrentProcessId > i' cd ''
buf=.mema 8
h=.0
found=.0
for. i.64 do.
 h=.>{.'user32.dll FindWindowExW > x x x x *w' cd 0;h;0;(7 u: y),u: 0
 if. h=0 do. break. end.
 'user32.dll GetWindowThreadProcessId > i x x' cd h;buf
 if. mypid=+/(256^i.4)*a.i.memr buf,0,4,2 do.
  found=.h
  break.
 end.
end.
memf buf
found
)
NB. Live main-window handle: remembered at start-up, found again by title if it changed.
mainhandle=:3 :0
alive=.mainhwnd>0
if. alive do. alive=.0~:>{.'user32.dll IsWindow > i x' cd mainhwnd end.
if. -.alive do. mainhwnd=:ownhwnd MAINTITLE end.
mainhwnd
)
NB. Create the Scan / Refresh form: non-modal and owned by the main window, or r7's modal form as the safe fallback.
scanopen=:3 :0
wd 'psel catalogue'
main=.mainhandle''
wd SCANFORM rplc 'pc scanplan owner;';'pc scanplan;'
owned=.0
if. main do.
 dlg=.ownhwnd 'Scan / Refresh'
 if. dlg do.
  'user32.dll SetWindowLongPtrW > x x i x' cd dlg;_8;main
  owned=.main=>{.'user32.dll GetWindow > x x i' cd dlg;4
 end.
end.
if. -.owned do.
 if. wdisparent 'scanplan' do. wd 'psel scanplan;pclose;psel catalogue' end.
 wd SCANFORM
end.
scanowned=:owned
scanmodalflag=:1
)
NB. Center the complete outer window, then clamp to its owner's monitor work area.
scanplacement=:3 :0
'parent child work'=.y
size=.2}.child
point=.(2{.parent)+<.-:((2}.parent)-size)
lower=.2{.work
upper=.lower>.((2}.work)-size)
lower>.upper<.point
)
NB. x is the form name; y=1 also shrinks the window to fit its monitor's work area.
scancenterform=:4 :0
try.
 wd 'psel ',x,';pactive'
 hwnd=.'user32 GetActiveWindow > x' cd ''
 if. x-:'scanplan' do.
  known=.ownhwnd 'Scan / Refresh'
  if. known do. hwnd=.known end.
 end.
 owner=.'user32 GetWindow > x x i' cd hwnd;4
 assert. owner~:0
 queried=.'user32 GetWindowRect i x *i' cd owner;4#0
 assert. 0{::queried
 parentrect=.2{::queried
 queried=.'user32 GetWindowRect i x *i' cd hwnd;4#0
 assert. 0{::queried
 childrect=.2{::queried
 monitor=.'user32 MonitorFromWindow > x x i' cd owner;2
 queried=.'user32 GetMonitorInfoW i x *i' cd monitor;40,9#0
 assert. 0{::queried
 info=.2{::queried
 rect=.3 : '(2{.y),((2}.y)-2{.y)'
 work=.rect 5 6 7 8{info
 crect=.rect childrect
 if. y do. crect=.(2{.crect),(2}.crect)<.2}.work end.
 point=.scanplacement (rect parentrect);crect;work
 size=.y{0 0,:2}.crect
 assert. 'user32 SetWindowPos > i x x i i i i i' cd hwnd;0;({.point);({:point);({.size);({:size);y{21 20
catch.
 (13!:12'') fwrite SESSION,'/scan-position-error.txt'
end.
)
scancenter=:3 :'''scanplan'' scancenterform 0'
scanready=:3 :0
wd 'psel scanplan'
ready=.(0<#scanfield 'output')*.0<#'target' jget scaninputs''
if. 0=0".wd 'get operation select' do. ready=.ready*.destinationvalid end.
wd 'set prepare enable ',":ready*.-.scanrunning
)
scanconfigure=:3 :0
scaninvalidate''
data=.scaninputs''
destinationvalid=:0
wd 'set prepare enable 0;set destination enable 0;set identitydetails enable 0'
uilast=:scanrequest ('operation';'configure'),data
)
SCANFORM=:0 :0
pc scanplan owner;
pn "Scan / Refresh";
bin v;
cc caution static;cn "Establish a baseline in a separate catalogue, or refresh a registered baseline. Existing snapshots are preserved.";
cc operation combobox;set operation items "Establish new baseline" "Refresh catalogue";set operation select 0;
bin h;
cc connected combobox;
cc drives button;cn "Refresh connected drives";
bin z;
cc advanced checkbox;cn "Advanced: use an explicit local folder path instead";
bin h;
cc manual edit;set manual enable 0;
cc sourcebrowse button;cn "Browse...";set sourcebrowse enable 0;
bin z;
bin h;
cc registered combobox;set registered enable 0;
cc locate button;cn "Locate existing catalogue...";set locate enable 0;
bin z;
cc identity checkbox;cn "Refresh: I confirm this registered computer, physical drive and volume match the selected drive";set identity enable 0;
cc outputlabel static;cn "Catalogue destination";
bin h;
cc output edit readonly;
set output placeholder "Choose or create a catalogue (.sqlite)…";
cc destination button;cn "Browse…";set destination enable 0;
cc identitydetails button;cn "Identity details…";
bin z;
cc prepare button;cn "Preview Scan";set prepare enable 0;
minwh 1000 260;cc progress editm readonly;
cc elapsed static;cn "Elapsed: 00:00:00";
cc confirm button;cn "Preview Scan first";set confirm enable 0;
cc stop button;cn "Cancel scan safely";set stop enable 0;
cc close button;cn "Close dialog";
bin z;
pshow;
)
catalogue_scan_button=:3 :0
if. -.wdisparent 'scanplan' do.
 scanopen''
 workcontrols -.busy
 scancenter''
else.
 wd 'psel scanplan;pshow'
end.
scanlastsecond=:_1
scanclock''
wd 'psel scanplan;pactive'
if. (-.scanrunning)*.loaded do.
 baselinesource=:currentdatabase
 wd 'psel scanplan;set operation select 0'
 if. selectedkind do.
  paths=.scanpath each ('database'&jget) each registry_rows
 else.
  paths=.0$a:
  for_record.registry_rows do.
   record=.>record
   source=.''
   if. (< 'baseline_source') e.{.record do. source=.'baseline_source' jget record end.
   paths=.paths,<scanpath source
  end.
 end.
 matches=.I.paths=<scanpath currentdatabase
 if. #matches do.
  scan_catalogue_id=:'id' jget >({.matches){registry_rows
  baselinesource=:''
  wd 'set operation select 1'
 end.
end.
if. scanrunning do.
 scancontrols 0
 'progress' scantext activepreview,LF,'Scan in progress. Cancel scan safely to stop.'
else.
 scanplan_drives_button''
end.
)
scanplan_drives_button=:3 :0
scaninvalidate''
wd 'psel scanplan;set prepare enable 0;set operation enable 0'
'progress' scantext 'Reading connected local drives. No scan is started.'
uilast=:scanrequest ,:('operation';'drives')
)
scanplan_operation_select=:3 :0
scan_catalogue_id=:''
baselinesource=:''
wd 'psel scanplan;set identity value 0;set registered select -1'
'output' scantext ''
scanconfigure''
)
scanplan_connected_select=:3 :0
wd 'psel scanplan;set identity value 0'
NB. Keep the chosen registered catalogue (the dropdown still shows it); only the drive changed.
scanconfigure''
)
scanplan_registered_select=:3 :0
wd 'psel scanplan'
idx=.0".wd 'get registered select'
scan_catalogue_id=:''
NB. Global assignment: a local one would shadow it and the request would carry no catalogue.
if. (idx>:0)*.idx<#registry_rows do. scan_catalogue_id=:'id' jget >idx{registry_rows end.
wd 'set identity value 0'
scanconfigure''
)
scanplan_advanced_button=:3 :0
wd 'psel scanplan'
enabled=.wd 'get advanced value'
wd 'set manual enable ',enabled
wd 'set sourcebrowse enable ',enabled
wd 'set identity value 0'
scanconfigure''
)
scanplan_identity_button=:scaninvalidate
scanplan_manual_change=:3 :0
wd 'psel scanplan;set identity value 0'
if. 0=0".wd 'get operation select' do. scanconfigure'' else. scaninvalidate'' end.
)
scanplan_sourcebrowse_button=:3 :0
wd 'psel scanplan'
path=.wd 'mb dir "Select source folder" "',((scanfield 'manual') rplc '"';''),'"'
if. #path do.
 'manual' scantext path
 scanplan_manual_change''
 if. 1=0".wd 'get operation select' do. scanconfigure'' end.
end.
)
scanplan_destination_button=:3 :0
wd 'psel scanplan'
if. 0~:0".wd 'get operation select' do. return. end.
directory=.lastdestination
if. -. #directory do.
 if. fexist manageddirectory,'/destination-directory.txt' do. directory=.fread manageddirectory,'/destination-directory.txt' end.
end.
NB. Initial path is a directory; Python adds an editable suggested filename from the volume and scan root.
if. #directory do.
 directory=.directory rplc '\';'/'
 if. '/'~:{:directory do. directory=.directory,'/' end.
end.
scancontrols 0
wd 'psel scanplan;pactive'
owner=.'user32 GetActiveWindow > x' cd ''
uilast=:scanrequest (('operation';'choose-destination'),scaninputs''),('picker_owner';":owner),:'initial_directory';directory
)
scanplan_identitydetails_button=:3 :0
wd 'psel scanplan'
if. fexist SESSION,'/scan-identity.txt' do.
 wd 'pc scanidentity owner;pn "Catalogue identity evidence";bin v;minwh 780 340;cc evidence editm readonly;cc close button;cn "Close evidence";bin z'
 wd 'set evidence text *',fread SESSION,'/scan-identity.txt'
 wd 'pshow;pactive'
 'scanidentity' scancenterform 1
else.
 wdinfo 'Identity details';'Choose a registered catalogue or prepare a preview to inspect its complete identity evidence.'
end.
)
scanidentity_close_button=:3 : 'wd ''psel scanidentity;pclose;psel scanplan;pactive'''
scanidentity_close=:scanidentity_close_button
scanplan_locate_button=:3 :0
path=.mbopen cataloguechooser 'Locate refresh-capable catalogue'
if. #path do.
 lastbrowse=:parentdir path
 savepreferences''
 pendingcatalogue=:path
 scaninvalidate''
 scanrequest (2 2)$'operation';'remember';'database';path
end.
)
scanplan_prepare_button=:3 :0
if. (0=0".wd 'get operation select')*.(-.destinationvalid)+.0=#scanfield 'output' do.
 scaninvalidate''
 'progress' scantext 'Choose a valid new .sqlite catalogue using Browse… first.'
 return.
end.
scaninvalidate''
data=.scaninputs''
pendingpreview=:enc_json |:data
previewrequest=:scanrequest ('operation';'prepare'),data
wd 'psel scanplan;set prepare enable 0'
'progress' scantext 'Checking the selected drive, recorded identity and destination. No scan has started.'
)
scanplan_confirm_button=:3 :0
data=.scaninputs''
if. (-.previewvalid)+.-.previewsignature-:enc_json |:data do.
 scaninvalidate''
 'progress' scantext 'Selection changed or no valid preview exists. Use Preview Scan again.'
 return.
end.
plan=.fread SESSION,'/scan-plan.txt'
if. 2~:2 3 wdquery 'Confirm the exact previewed target and destination';plan do. return. end.
if. -.previewsignature-:enc_json |:scaninputs'' do. scaninvalidate'' return. end.
nonce=.previewnonce
confirmation=:previewconfirmation
scaninvalidate''
scanrunning=:1
scancancelling=:0
scanstarted=:6!:1''
scanelapsed=:0
scanlastsecond=:_1
scanresultcatalogue=:''
scanclock''
wd 'psel scanplan;pactive'
activepreview=:plan
scancontrols 0
scanrequest (('operation';'start'),data),('nonce';nonce),:'confirmation';confirmation
)
scanplan_stop_button=:3 :0
if. -.scanrunning do. return. end.
scancancelling=:1
scaninvalidate''
'cancel' fwrite SESSION,'/scan-cancel'
'progress' scantext 'Stopping safely. Durable scan checkpoints and the earlier published inventory are preserved.'
scancontrols 0
)
scanplan_close=:3 :0
if. scanrunning do.
 NB. Closing an active modal dialog requests the same durable cancellation.
 scanplan_stop_button''
 return.
end.
scaninvalidate''
scanmodalflag=:0
wd 'psel scanplan;pclose;psel catalogue;pshow;pactive'
workcontrols -.busy
if. #scanresultcatalogue do.
 database=.scanresultcatalogue
 scanresultcatalogue=:''
 opendatabase database
end.
)
scanplan_close_button=:scanplan_close
scan_poll=:3 :0
if. fexist SESSION,'/catalogue-list.json' do.
 text=.fread SESSION,'/catalogue-list.json'
 if. (2=3!:0 text)*.-.text-:lastregistry do.
  lastregistry=:text
  registry_rows=: 'catalogues' jget dec_json text
  for_record.registry_rows do.
   record=.>record
   addcatalogue ('database' jget record);'active'
  end.
  refreshcatalogues''
  showorigin''
  if. wdisparent 'scanplan' do.
   'registered' scanitems rowlabel each registry_rows
   ids=.('id'&jget) each registry_rows
   relocated=.0
   if. #pendingcatalogue do.
    paths=.scanpath each ('database'&jget) each registry_rows
    matches=.I.paths=<scanpath pendingcatalogue
    if. #matches do.
     scan_catalogue_id=:>({.matches){ids
     relocated=.1
    else.
     'progress' scantext 'The chosen file is not a refresh-capable registered catalogue (no recorded scan registration was found in it).'
    end.
    pendingcatalogue=:''
   end.
   idx=.ids i.<scan_catalogue_id
   if. idx<#ids do. wd 'set registered select ',":idx end.
   NB. A located catalogue must go through the same configure step as a dropdown choice, so its path,
   NB. identity details and Preview Scan state are refreshed from the service.
   if. relocated do.
    wd 'psel scanplan;set identity value 0'
    scanconfigure''
   end.
  end.
 end.
end.
if. wdisparent 'scanplan' do.
 if. previewvalid do.
  if. ((6!:1'')>previewexpires)+.-.previewsignature-:enc_json |:scaninputs'' do. scaninvalidate'' end.
 end.
 if. fexist SESSION,'/scan-ui.json' do.
  text=.fread SESSION,'/scan-ui.json'
  if. (2=3!:0 text)*.-.text-:lastui do.
   lastui=:text
   value=.dec_json text
   if. uilast='request_id' jget value do.
    operation=.'operation' jget value
    if. 'failed'-:>'status' gethash_json value do.
     scaninvalidate''
     destinationvalid=:0
     if. (<'database')e.{.value do. 'output' scantext 'database' jget value end.
     'progress' scantext 'message' jget value
     scancontrols 1
    elseif. operation-:'choose-destination' do.
     NB. Cancel leaves the destination and its bound preview unchanged.
     scancontrols 1
    elseif. operation-:'drives' do.
     drive_rows=:'drives' jget value
     'connected' scanitems rowlabel each drive_rows
     wd 'set connected select -1;set operation enable 1'
     'registered' scanitems rowlabel each registry_rows
     scanconfigure''
    else.
     if. operation-:'destination' do. scaninvalidate'' end.
     'output' scantext 'database' jget value
     scan_catalogue_id=:'catalogue_id' jget value
     ids=.('id'&jget) each registry_rows
     idx=.ids i.<scan_catalogue_id
     wd 'set registered select ',":(idx<#ids){::_1;idx
     isnew=.0=0".wd 'get operation select'
     notice=.'message' jget value
     destinationvalid=:0<#'database' jget value
     if. (< 'destination_valid')e.{.value do.
      valid=.'destination_valid' jget value
      destinationvalid=:(1-:valid)+.'json_true'-:valid
     end.
     if. isnew*.destinationvalid do.
      lastdestination=:parentdir 'database' jget value
      try. lastdestination fwrite manageddirectory,'/destination-directory.txt' catch.
       notice=.notice,LF,'Destination selected, but its folder preference could not be saved.'
      end.
     end.
     wd 'set destination enable ',":isnew
     wd 'set registered enable ',":-.isnew
     wd 'set identity enable ',":-.isnew
     wd 'set locate enable ',":-.isnew
     scanready''
     scancontrols 1
     'progress' scantext notice
    end.
   end.
  end.
 end.
end.
if. fexist SESSION,'/scan-status.json' do.
 text=.fread SESSION,'/scan-status.json'
 if. (2=3!:0 text)*.-.text-:lastscan do.
  lastscan=:text
  info=.dec_json text
  status=.'status' jget info
  if. status-:'failed' do. destinationvalid=:0 end.
  if. (<status)e.'completed';'partial';'cancelled';'failed' do.
   if. scanrunning do.
    scanelapsed=:0>.<.(6!:1'')-scanstarted
    scanlastsecond=:_1
   end.
   scanrunning=:0
   scancancelling=:0
   if. wdisparent 'scanplan' do.
    wd 'psel scanplan'
    if. 0=0".wd 'get operation select' do. destinationvalid=:0 end.
   end.
   if. (<status)e.'completed';'partial' do.
    if. (<'database')e.{.info do. scanresultcatalogue=:'database' jget info end.
   end.
  end.
  'status' settext 'Scan / Refresh: ',status,' — see scan dialog. Saved catalogues remain available when source drives disconnect.'
  if. wdisparent 'scanplan' do.
   shown=.fread SESSION,'/scan-status.txt'
   if. 2=3!:0 shown do. 'progress' scantext shown end.
   if. (0=0".wd 'get operation select')*.(<status)e.'completed';'partial';'cancelled';'failed' do.
    'progress' scantext (scanfield 'progress'),LF,'For another new baseline, choose a new filename. To append history, select Refresh and its registered catalogue. Close dialog remains available.'
   end.
   wd 'set prepare enable 1'
   if. -.scanrunning do. scancontrols 1 else. scancontrols 0 end.
   if. status-:'prepared' do.
    if. (previewrequest='request_id' jget info)*.pendingpreview-:enc_json |:scaninputs'' do.
     previewvalid=:1
     previewnonce=:'nonce' jget info
     previewconfirmation=:'confirmation' jget info
     previewsignature=:pendingpreview
     previewexpires=:(6!:1'')+300
     wd 'set confirm text *','action_label' jget info
     wd 'set confirm enable 1'
    else.
     'progress' scantext 'Selection changed. The previous preview was discarded; use Preview Scan again.'
    end.
   else.
    scaninvalidate''
   end.
  end.
 end.
end.
scanclock''
wd 'psel catalogue'
)
