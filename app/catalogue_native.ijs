NB. Native session/process ownership. Windows runtime APIs, no command shell.
require 'task convert/json'
coclass 'cataloguenative'
coinsert 'jtask'
workerhandle=:0
servicehandle=:0
browsehandle=:0
closing=:0
lastworker=:_2
lastservice=:_2
GetExitCodeProcess=: 'kernel32 GetExitCodeProcess i x *i'&cd
GetCurrentProcessId=: 'kernel32 GetCurrentProcessId > i'&cd

env=:4 :0
value=.2!:5 y
if. 2~:3!:0 value do. x else. value end.
)
NB. Normalize absolute local paths and retain the fallback's software-only boundary.
fullpath=:3 :0
'length input capacity buffer pointer'=. 'kernel32 GetFullPathNameW i *w i *w x' cd (uucp y);32768;(32768$u:' ');0
assert. (length>0)*.length<32768
(utf8 length{.buffer) rplc '\';'/'
)
outside=:3 :0
path=.fullpath y
root=.tolower (fullpath APPROOT),'/'
assert. -.root-:(#root){.(tolower path),'/'
path
)
quotej=:3 :0
'''' , (y rplc '''';'''''') , ''''
)
NB. Only executable/script/file paths are quoted. No shell interpolation.
quotewin=:3 :0
assert. -. '"' e.y
'"',y,'"'
)
newuuid=:3 :0
'rc bytes'=.'ole32 CoCreateGuid i *c' cd <16#{.a.
assert. 0=rc
hex=.,'0123456789abcdef'{~16 16 #:a.i.bytes
(8{.hex),'-',(4{.8}.hex),'-',(4{.12}.hex),'-',(4{.16}.hex),'-',20}.hex
)
NB. A failed bootstrap write must never look like a slow catalogue calculation.
writechecked=:4 :0
written=.x fwrite y
if. written~:#x do.
 smoutput 'Could not write private runtime file (check path length/permissions): ',y
 assert.0
end.
i.0 0
)
NB. Hidden process, retained handle, no inherited console or shell command.
startprocess=:3 :0
si=.szero STARTUPINFO
si=.(sint #STARTUPINFO) 'Cbyt' sset STARTUPINFO si
si=.(sint STARTF_USESHOWWINDOW) 'Flag' sset STARTUPINFO si
pi=.szero PROCESSINFO
'r pi'=.0 _1{CreateProcessF 0;(uucp y);0;0;0;16b08000000;0;0;si;pi
if. 0=r do. 0 return. end.
CloseHandle ptr Thrh sget PROCESSINFO pi
ptr Proh sget PROCESSINFO pi
)
exitcode=:3 :0
if. 0=y do. 2 return. end.
'rc code'=.0 _1{GetExitCodeProcess y;,0
if. rc do. {.code else. 6 end.
)
state=:4 :0
'code file'=.y
text=.enc_json |:('status';'exit_code'),.(x;code)
text fwrite SESSION,'/',file
)
poll=:3 :0
code=.exitcode workerhandle
if. code~:lastworker do.
 lastworker=:code
 ((code=259){::'exited';'running') state code;'worker-state.json'
end.
code=.exitcode servicehandle
if. code~:lastservice do.
 lastservice=:code
 ((code=259){::'exited';'running') state code;'scan-service-state.json'
end.
)
shutdown=:3 :0
if. closing do. return. end.
closing=:1
for_name.'quit';'cancel';'scan-cancel' do. 'stop' fwrite SESSION,'/',>name end.
NB. Read-only worker can be terminated after its cancellation grace period.
if. workerhandle do.
 if. 258=WaitForSingleObject workerhandle;15000 do.
  TerminateProcess workerhandle;1
  WaitForSingleObject workerhandle;5000
 end.
 'exited' state (exitcode workerhandle);'worker-state.json'
 CloseHandle workerhandle
 workerhandle=:0
end.
NB. DC4 browse helper is read-only: it exits when it sees the session quit file; terminate only after a grace period.
if. browsehandle do.
 if. 258=WaitForSingleObject browsehandle;5000 do. TerminateProcess browsehandle;1 end.
 CloseHandle browsehandle
 browsehandle=:0
end.
NB. Never terminate acquisition mid-checkpoint. Keep Qt responsive while it stops.
if. servicehandle do.
 while. 258=WaitForSingleObject servicehandle;0 do.
  wd 'msgs'
  idlewait=.'kernel32 Sleep > n i' cd 50
 end.
 'exited' state (exitcode servicehandle);'scan-service-state.json'
 CloseHandle servicehandle
 servicehandle=:0
end.
'closed' fwrite SESSION,'/native-closed'
if. hadpoll do. native_poll_z_=:previouspoll f. else. 4!:55 <'native_poll_z_' end.
if. hadshutdown do. native_shutdown_z_=:previousshutdown f. else. 4!:55 <'native_shutdown_z_' end.
i.0 0
)
start=:3 :0
assert. IFWIN*.IFQT
assert. 0=workerhandle
ARCHIVE_UUID_z_=:newuuid''
parent=.outside (2!:5 'TEMP') env 'DRIVE_CATALOGUE_RUNTIME_PARENT'
SESSION_z_=: (parent rplc '\';'/'),'/drive-catalogue-jqt-',newuuid''
assert. 1=1!:5 <SESSION
hadpoll=:3=4!:0<'native_poll_z_'
if. hadpoll do. previouspoll=:native_poll_z_ f. end.
hadshutdown=:3=4!:0<'native_shutdown_z_'
if. hadshutdown do. previousshutdown=:native_shutdown_z_ f. end.
native_poll_z_=:poll_cataloguenative_
native_shutdown_z_=:shutdown_cataloguenative_
try.
 directory=.outside ((2!:5 'LOCALAPPDATA'),'/DriveCatalogue/catalogues') env 'DRIVE_CATALOGUE_DIRECTORY'
 directory writechecked SESSION,'/catalogue-directory.txt'
 python=. '' env 'DRIVE_CATALOGUE_PYTHON'
 if. 0=#python do.
  python=. (2!:5 'LOCALAPPDATA'),'/Python/bin/python.exe'
  if. -.fexist python do. python=.'python.exe' end.
 end.
 PYTHON_z_=:python
 NB. Publish the existing registry read-only even if acquisition is unavailable.
 registry=.directory,'/catalogues.json'
 if. fexist registry do. (fread registry) writechecked SESSION,'/catalogue-list.json' end.
 config=.'NATIVE_PARENT_z_=:',(":GetCurrentProcessId''),LF,'SESSION_z_=:',(quotej SESSION),LF,'APPROOT_z_=:',(quotej APPROOT),LF,'ARCHIVE_UUID_z_=:',(quotej ARCHIVE_UUID),LF
 wrapper=.config,'boot=:3 :0',LF,'try.',LF,'load ',(quotej APPROOT,'/catalogue_app_worker.ijs'),LF,'catch.',LF,'(13!:12'''') fwrite SESSION,''/worker.log''',LF,'exit 1',LF,'end.',LF,')',LF,'boot''''',LF
 wrapper writechecked SESSION,'/worker.ijs'
 NB. -js uses an ASCII sentence so J's Windows argv decoding cannot damage
 NB. a Unicode session path. The loaded filename is reconstructed as UTF-8.
 workerload=.'load a.{~',":a.i.SESSION,'/worker.ijs'
 NB. A personal startup.ijs may itself load this application. Background
 NB. workers must boot the installed libraries without executing that script.
 boot=.fread jpath '~system/util/boot.ijs'
 assert. 1 e. 'f=. jpath ''~config/startup.ijs''' E.boot
 boot=.boot rplc ('f=. jpath ''~config/startup.ijs''');'f=. '''''
 boot writechecked SESSION,'/worker-boot.ijs'
 profile=.fread jpath '~bin/profile.ijs'
 assert. 1 e. '0!:0 <jpathsep system_:,''/util/boot.ijs''' E.profile
 profile=.profile rplc ('0!:0 <jpathsep system_:,''/util/boot.ijs''');('0!:0 <',quotej SESSION,'/worker-boot.ijs')
 profile writechecked SESSION,'/runtime-profile.ijs'
 NB. Portable launchers supply an isolated profile for every J process.
 workerprofile=. (APPROOT,'/catalogue_runtime_profile.ijs') env 'DRIVE_CATALOGUE_PORTABLE_PROFILE'
 if. -.workerprofile-:APPROOT,'/catalogue_runtime_profile.ijs' do.
  (fread APPROOT,'/portable_bootstrap.ijs') writechecked SESSION,'/runtime-profile.ijs'
 end.
 workerhandle=:startprocess (quotewin jpath '~bin/jconsole.exe'),' -jprofile ',(quotewin workerprofile),' -js ',quotewin workerload
 assert. 0~:workerhandle
 command=.(quotewin python),' ',(quotewin APPROOT,'/catalogue_scan_service.py'),' --session ',(quotewin SESSION),' --catalogue-directory ',(quotewin directory),' --parent-pid ',":GetCurrentProcessId''
 servicehandle=:startprocess command
 if. 0=servicehandle do. 'Could not start the Python scanner helper. Set DRIVE_CATALOGUE_PYTHON to an installed Python executable.' fwrite SESSION,'/scan-service.log' end.
 NB. DC4: database-backed browse helper (read-only). Optional: the legacy in-memory engine is used if it cannot start.
 if. -.'arrays'-:'db' env 'DRIVE_CATALOGUE_BROWSE_ENGINE' do.
  browsecommand=.(quotewin python),' ',(quotewin APPROOT,'/catalogue_browse_service.py'),' --session ',(quotewin SESSION),' --parent-pid ',(":GetCurrentProcessId''),' --jbin ',quotewin jpath '~bin'
  browsehandle=:startprocess browsecommand
 end.
 poll''
 archive=. '' env 'DRIVE_CATALOGUE_ARCHIVE'
 active=. '' env 'DRIVE_CATALOGUE_ACTIVE'
 database=. '' env 'DRIVE_CATALOGUE_DATABASE'
 kind=. 'archive' env 'DRIVE_CATALOGUE_KIND'
 if. 0=#database do.
  if. #active do. database=.active [ kind=.'active' else. database=.archive end.
 end.
 if. #database do.
  NB. Binary J configuration preserves UTF-8 exactly, avoiding the installed
  NB. JSON encoder's byte-oriented Unicode escaping. Python fallback keeps JSON.
  (3!:1 kind;database;archive;active) writechecked SESSION,'/startup.bin'
 end.
 smokemode=. '0' env 'DRIVE_CATALOGUE_SMOKE'
 if. smokemode -: ,'1' do. 'test' fwrite SESSION,'/smoke' end.
 if. (<smokemode) e. 'large';'cancel' do. smokemode fwrite SESSION,'/smoke' end.
 smoutput 'Private native runtime session: ',SESSION
 NB. The GUI installs a Qt timer and returns. Do not keep J busy in a loop
 NB. or shut down helpers here; the close handler owns their lifecycle.
 load APPROOT,'/catalogue_app.ijs'
catch.
 error=.13!:12''
 error fwrite SESSION,'/native-error.txt'
 shutdown''
 smoutput error
 return.
end.
)
NB. Loading from jconsole opens the sibling JQt; loading in JQt uses this process.
entry=:3 :0
if. IFQT do.
 start''
else.
 assert. IFWIN
 sentence=.'load a.{~',":a.i.drive_catalogue_file
 handle=.startprocess (quotewin jpath '~bin/jqt.exe'),' -js ',quotewin sentence
 assert. 0~:handle
 CloseHandle handle
end.
)
cocurrent 'base'
