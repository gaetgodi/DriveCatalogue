NB. Separate J engine process. Private serialized noun IPC; no UI or scanning.
load APPROOT,'/catalogue_app_model.ijs'
cocurrent 'base'
m=: (SESSION,'/cancel') conew 'catalogueappmodel'
NB. Native workers stop when their owning GUI dies, including without Python.
parenthandle=:0
setupowner=:3 :0
if. 0=4!:0<'NATIVE_PARENT_z_' do.
 parenthandle=: 'kernel32 OpenProcess > x i i i' cd 16b100000;0;NATIVE_PARENT
 assert. 0~:parenthandle
end.
)
setupowner''
'ready' fwrite SESSION,'/worker-ready'
worker=:3 :0
while. -.fexist SESSION,'/quit' do.
 if. parenthandle do.
  if. 258~:'kernel32 WaitForSingleObject > i x i' cd parenthandle;0 do.
   'quit' fwrite SESSION,'/quit'
   break.
  end.
 end.
 if. fexist SESSION,'/request.ready' do.
  try.
   'serial operation args'=.3!:2 fread SESSION,'/request.bin'
   ferase SESSION,'/request.ready'
   ('Worker accepted request: ',operation) fwrite SESSION,'/progress.txt'
   workerclock=.6!:1''
   select. operation
   case. 'snapshots' do. value=.snapshots__m args
   case. 'open' do. value=.open__m args
   case. 'query' do. value=.query__m args
   case. 'errors' do. value=.errors__m''
   case. 'detail' do. value=.detail__m args
   case. 'export' do. value=.export__m args
   case. 'tree' do. value=.tree__m args
   case. 'ms' do. value=.ms__m args
   case. 'inv' do. value=.inv__m args
   case. 'locate' do. value=.locate__m args
   case. 'close' do. value=.close__m''
   case. do. assert.0
   end.
   ('request ',(":serial),' ',operation,' worker calculation') logtime__m workerclock
   reply=.serial;operation;1;<value
  catch.
   message=.13!:12''
   NB. Errors signalled by the browse helper carry a 'DC: ' prefix; present only their own text.
   if. operation-:'inv' do.
    NB. DC6A: an Inventory error (cancellation included) is shown in the Inventory window and never closes the open snapshot.
    hit=.I. 'DC: ' E. message
    if. #hit do.
     message=.(4+{.hit)}.message
     message=.({.(I. message e. '|',LF),#message){.message
    end.
   elseif. 'DC: '-:4{.message do.
    message=.>{.<;._2 message,LF
    message=.(({:I. ': ' E. message)<.#message){.message
    message=.4}.message
   else.
    try. close__m'' catch. end.
   end.
   reply=.serial;operation;0;message
  catcht.
   try. close__m'' catch. end.
   reply=.serial;operation;0;'SQLite read failed; reopen the recorded snapshot.'
  end.
  replyclock=.6!:1''
  (3!:1 reply) fwrite SESSION,'/reply.bin'
  'reply serialization and write' logtime__m replyclock
  'ready' fwrite SESSION,'/reply.ready'
 end.
 NB. Idle wait: 6!:3 busy-waits in this J build (~100% of a core). Block in the kernel for 100 ms instead;
 NB. waiting on the owner process handle also ends the wait at once if the GUI dies.
 if. parenthandle do. idlewait=.'kernel32 WaitForSingleObject > i x i' cd parenthandle;100
 else. idlewait=.'kernel32 Sleep > n i' cd 100 end.
end.
destroy__m''
if. parenthandle do. 'kernel32 CloseHandle > i x' cd parenthandle end.
)
worker''
exit 0
