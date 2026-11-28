NB. Stage 5 model: only this worker-side adapter calls the accepted array engine.
NB. Public: open, snapshots, query, detail, close. No source filesystem access.
stage5_model_marker_z_=:0
stage5_model_file_z_=: > (4!:4 <'stage5_model_marker_z_'){4!:3''
NB. The previous in-memory engine needs the J data/sqlite addon. A J without it (for example a plain J 9.8 install) must
NB. not stop the worker: the database-backed engine uses only Python. The failure is kept and reported if (and only if)
NB. a legacy catalogue or DRIVE_CATALOGUE_BROWSE_ENGINE=arrays actually needs the engine.
legacyerror_z_=:''
loadlegacy_z_=:3 :0
try.
 load stage5_model_file_z_ rplc 'catalogue_app_model.ijs';'catalogue_arrays.ijs'
catch.
 legacyerror_z_=:13!:12''
 NB. The worker loop calls logtime__m (a legacy utility that only appends to a timing log) after every request.
 logtime_catalogueappmodel_=:]
end.
i.0 0
)
loadlegacy_z_''
coclass 'catalogueappmodel'
coinsert 'cataloguearrayutils'
create=:3 :0
cancelpath=:y
d=:''
dbmode=:0
)
close=:3 :0
if. #d do. destroy__d'' end.
d=:''
dbmode=:0
)
NB. ---- DC4: database-backed engine ------------------------------------------------------------------------------
NB. For active catalogues the worker asks the Python browse helper (catalogue_browse_service.py) instead of loading
NB. the whole snapshot into J arrays. Same session-file protocol as the scan helper; every text field is hex-encoded
NB. UTF-8 so names cross unchanged. DRIVE_CATALOGUE_BROWSE_ENGINE=arrays selects the previous in-memory engine, which
NB. is also the automatic fallback when the helper cannot start and the only engine for legacy archive catalogues.
legacyrequired=:3 :0
if. #legacyerror_z_ do.
 dbfail 'This catalogue needs the previous in-memory engine, which needs the J data/sqlite addon (not installed in this J). Install it with the J package manager, or use the bundled DiskCatalogue runtime. (',(>{.<;._2 legacyerror_z_,LF),')'
end.
)
hexdigits=:'0123456789ABCDEF'
hex=:3 :0
if. 0=#y do. '' return. end.
,hexdigits{~16 16 #: a.i.y
)
unhex=:3 :0
if. 0=#y do. '' return. end.
a.{~16 #."1 (_2 ]\ hexdigits i. y)
)
dbavailable=:3 :0
NB. Direct model use outside the packaged application (no private session) always uses the in-memory engine.
if. _1=4!:0<'SESSION_z_' do. 0 return. end.
engine=.2!:5 'DRIVE_CATALOGUE_BROWSE_ENGINE'
if. (2=3!:0 engine)*.engine-:'arrays' do. 0 return. end.
tries=.0
while. (-.fexist SESSION,'/browse-service-ready')*.tries<300 do.
 if. fexist SESSION,'/browse-service-closed' do. 0 return. end.
 'kernel32 Sleep > n i' cd 100
 tries=.>:tries
end.
fexist SESSION,'/browse-service-ready'
)
NB. Signal an error whose text reaches the GUI (the worker strips the 'DC:' marker and J's trailer).
dbfail=:3 :0
('DC: ',y) 13!:8 (3)
)
NB. y: boxed (key;value) pairs. Returns the parsed reply: ok;error;texts;nums;rows;children
browsecall=:3 :0
body=.''
for_pair.y do.
 kv=.>pair
 body=.body,(>0{kv),TAB,(hex >1{kv),LF
end.
ferase SESSION,'/browse-reply.ready'
body fwrite SESSION,'/browse-request.txt'
'' fwrite SESSION,'/browse-request.ready'
while. -.fexist SESSION,'/browse-reply.ready' do.
 assert. -.fexist SESSION,'/quit'
 assert. -.fexist SESSION,'/browse-service-closed'
 'kernel32 Sleep > n i' cd 10
end.
text=.fread SESSION,'/browse-reply.txt'
ferase SESSION,'/browse-reply.ready'
lines=.<;._2 text-.CR
ok=.(>{.lines)-:'OK'  NB. error replies start with an ERR line
error=.''
texts=.(0,2)$a:
nums=.(0,2)$a:
rows=.(0,6)$a:
children=.(0,3)$a:
snaps=.(0,5)$a:
kids=.(0,7)$a:
ulines=.0$a:
qlines=.0$a:
for_line.lines do.
 f=.<;._1 TAB,>line
 select. >{.f
 case. 'ERR' do. error=.unhex >1{f
 case. ,'S' do. texts=.texts,(1{f),<unhex >2{f
 case. ,'N' do. nums=.nums,(1{f),<>2{f
 case. ,'R' do. rows=.rows,(1{f),unhex each 2}.f
 case. ,'U' do. ulines=.ulines,<f
 case. ,'Q' do. qlines=.qlines,<f
 case. ,'K' do. kids=.kids,(unhex each 1 2 3{f),4 5 6 7{f
 case. ,'P' do. snaps=.snaps,unhex each 1}.f
 case. ,'C' do. children=.children,(unhex >1{f);(>2{f);>3{f
 end.
end.
msu=:ulines
msq=:qlines
(<ok),(<error),(<texts),(<nums),(<rows),(<children),(<snaps),<kids
)
getfield=:4 :0
NB. x: key; y: table of key;value  -> value or empty
i=.({."1 y) i. <x
if. i<#y do. >(<i,1){y else. '' end.
)
NB. Snapshots of an active catalogue from the helper (empty when the file is not an active catalogue).
dbsnapshots=:3 :0
r=.browsecall (<'op';'snapshots'),<'database';y
'ok error texts nums rows children snaps kids'=.r
if. -.ok do. dbfail error end.
if. ('derived' getfield nums)-:,'1' do. dbfail 'reason' getfield texts end.
if. 0=0".'active' getfield nums do. 0$a: return. end.
result=.0$a:
for_p. <"1 snaps do.
 'inventory scope scan label mount'=.>p
 result=.result,<('active';y;inventory;scope;scan);label;mount
end.
result
)
NB. DC3: lazy directory tree. y: parent directory path ('' is the root). Returns (kids table);root files;root bytes where each
NB. kids row is: parent;path;name;files below;bytes below;has children;direct files (the first three are text).
dbtree=:3 :0
r=.browsecall (<'op';'tree'),<'dir';y
'ok error texts nums rows children snaps kids'=.r
if. -.ok do. dbfail error end.
(<kids),(<0".'root_files' getfield nums),<0".'root_bytes' getfield nums
)
NB. y: row id;sort;descending, optionally followed by the active filters. Returns directory;position in its listing;direct files;kids rows for every ancestor.
dblocate=:3 :0
'id sort descending'=.3{.y
pairs=.(<'op';'locate'),(<'id';":id),(<'sort';sort),<'descending';":descending
if. 3<#y do.
 'name extension path low high start finish state hide'=.9{.3}.y
 pairs=.pairs,(<'filtered';'1'),(<'name';name),(<'extension';extension),(<'path';path),(<'low';low),(<'high';high),(<'start';start),(<'finish';finish),(<'state';state),<'hide';hide
end.
r=.browsecall pairs
'ok error texts nums rows children snaps kids'=.r
if. -.ok do. dbfail error end.
(<'directory' getfield texts),(<0".'position' getfield nums),(<0".'direct_files' getfield nums),<kids
)
tree=:3 :0
if. -.dbmode do. dbfail 'The directory tree needs the database-backed engine' end.
dbtree y
)
locate=:3 :0
if. -.dbmode do. dbfail 'Locate needs the database-backed engine' end.
dblocate y
)
NB. DC5: cross-catalogue operations. y: operation;filters;database text (LF separated);extra (key;value) pairs.
ms=:3 :0
'op filters dbs extra'=.y
pairs=.(<'op';op),(<'dbs';dbs)
inventory=.''
if. #filters do.
 args=.filters
 pathtext=.''
 if. 16=#args do.   NB. DC6A: the Inventory drill-down spec travels as the 16th filter item
  inventory=.>{:args
  args=.}:args
 end.
 if. 15=#args do.
  pathtext=.>{:args
  args=.}:args
 end.
 'dir recursive name extension low high start finish state sort descending page hidesystem'=.13{.args
 pagesize=.100
 if. 14=#args do. pagesize=.>{:args end.
 pairs=.pairs,(<'dir';''),(<'recursive';'1'),(<'name';name),(<'extension';extension),(<'path';pathtext),(<'low';low),(<'high';high),(<'start';start),(<'finish';finish),(<'state';state),(<'sort';sort),(<'descending';":descending),(<'page';":page),(<'hide';":hidesystem),(<'pagesize';":pagesize),<'inventory';inventory
end.
if. #extra do. pairs=.pairs,<extra end.   NB. extra is one (key;value) pair
r=.browsecall pairs
'ok error texts nums rows children snaps kids'=.r
if. -.ok do. dbfail error end.
(<texts),(<nums),(<rows),(<msu),<msq
)
NB. DC6A: Inventory operations (inv_catalogues, inv_view, inv_drill). y: boxed (key;value) pairs.
inv=:3 :0
r=.browsecall y
'ok error texts nums rows children snaps kids'=.r
if. -.ok do. dbfail error end.
(<texts),(<nums),(<rows),(<msu),<msq
)
NB. y: kind;database;inventory;scope;scan
dbopen=:3 :0
'kind database inventory scope scan'=.y
r=.browsecall (<'op';'open'),(<'database';database),(<'scope';scope),(<'scan';scan)
'ok error texts nums rows children snaps kids'=.r
if. -.ok do. dbfail error end.
dbmode=:1
'description' getfield texts
)
dbempty=:3 :0
(0,5)$a:
)
dbquery=:3 :0
'dir recursive name extension low high start finish state sort descending page hidesystem'=.13{.y
pagesize=.100
if. 14=#y do. pagesize=.>{:y end.
r=.browsecall (<'op';'query'),(<'dir';dir),(<'recursive';":recursive),(<'name';name),(<'extension';extension),(<'path';pathtext),(<'low';low),(<'high';high),(<'start';start),(<'finish';finish),(<'state';state),(<'sort';sort),(<'descending';":descending),(<'page';":page),(<'hide';":hidesystem),(<'pagesize';":pagesize)
'ok error texts nums rows children snaps kids'=.r
if. -.ok do.
 NB. Keep the snapshot open: a bad filter is reported, not fatal.
 coverage=.'Browser query not run.'
 res=.(<dbempty''),(<(0,3)$a:),(<'Query not run: ',error),(<'Fix the filter and apply again.'),(<coverage),(<i.0),(<0),<0 2$a:
 res return.
end.
outrows=.(0,5)$a:
pageids=.i.0
for_row.<"1 rows do.
 'id name directory size modified state'=.>row
 pageids=.pageids,0".>id
 outrows=.outrows,name;directory;size;modified;state
end.
outchildren=.children
res=.(<outrows),(<outchildren),(<'totaltext' getfield texts),(<'selectiontext' getfield texts),(<'coverage' getfield texts),(<pageids),(<0".'matchcount' getfield nums),<0 2$a:
res
)
dbdetail=:3 :0
r=.browsecall (<'op';'detail'),(<'id';":y)
'ok error texts nums rows children snaps kids'=.r
if. -.ok do. dbfail error end.
'text' getfield texts
)
dberrors=:3 :0
r=.browsecall ,<'op';'errors'
'ok error texts nums rows children snaps kids'=.r
if. -.ok do. dbfail error end.
'text' getfield texts
)
NB. y: query arguments (as for query), then the destination CSV path.
export=:3 :0
assert. dbmode
dest=.>{:y
args=.}:y
pathtext=:''
if. 15=#args do.
 pathtext=:>{:args
 args=.}:args
end.
'dir recursive name extension low high start finish state sort descending page hidesystem'=.13{.args
r=.browsecall (<'op';'export'),(<'dir';dir),(<'recursive';":recursive),(<'name';name),(<'extension';extension),(<'path';pathtext),(<'low';low),(<'high';high),(<'start';start),(<'finish';finish),(<'state';state),(<'sort';sort),(<'descending';":descending),(<'hide';":hidesystem),(<'destination';dest)
'ok error texts nums rows children snaps kids'=.r
if. -.ok do. dbfail error end.
'text' getfield texts
)
destroy=:3 :0
close''
codestroy''
)
NB. Discover recorded snapshots, never guess physical identities or latest/current mixtures.
NB. y = kind;database;session archive UUID. Result rows: engine args;display label;mount.
snapshots=:3 :0
'kind database archiveuuid'=.y
if. (kind-:'auto')+.kind-:'active' do.
 if. dbavailable'' do.
  found=.dbsnapshots database
  if. #found do. found return. end.
 end.
end.
legacyrequired''
db=.(database;'readonly nowal') conew 'psqlite'
try.
 sqlcmd__db 'PRAGMA query_only=ON'
 if. kind-:'auto' do.
  if. 1145263666={.sqlexec__db 'PRAGMA application_id' do.
   kind=.'active'
  else.
   assert. 2={.sqlexec__db 'SELECT count(*) FROM sqlite_master WHERE type=''table'' AND name IN (''scans'',''files'')'
   kind=.'archive'
  end.
 end.
 result=.0$a:
 if. kind-:'archive' do.
  'h c'=.sqlread__db 'SELECT scan_id,coalesce(label,source),coalesce(completed,started),coalesce(completed,'''') FROM scans ORDER BY scan_id DESC'
  for_i.i.#0{::c do.
   id=. ":i{0{::c
   status=. 'legacy completion unrecorded'
   if. #>i{3{::c do. status=.'legacy completion recorded; coverage unknown' end.
   label=. (>i{1{::c),' | ',(>i{2{::c),' | ',status,' | scan ',id
   result=.result,< (kind;database;archiveuuid;'';id);label;''
  end.
 else.
  assert. 1145263666={.sqlexec__db 'PRAGMA application_id'
  'h c'=.sqlread__db 'SELECT s.inventory_id,s.scope_id,s.scan_id,p.name,m.path,s.started_at,s.status,s.volume_id,m.mount_id,sc.relative_root FROM scan s JOIN mount m USING(mount_id) JOIN computer p USING(computer_id) JOIN scan_scope sc USING(scope_id) WHERE s.status IN (''completed'',''partial'',''cancelled'',''failed'') ORDER BY s.rowid DESC'
  for_i.i.#0{::c do.
   label=. (>i{3{::c),' | ',(>i{4{::c),' | ',(>i{5{::c),' | ',(>i{6{::c),' | scope ',(>i{9{::c),' | volume ',>i{7{::c
   args=.kind;database;(>i{0{::c);(>i{1{::c);>i{2{::c
   result=.result,<args;label;>i{4{::c
  end.
 end.
 sqlclose__db''
 result
catch.
 sqlclose__db''
 assert.0
catcht.
 sqlclose__db''
 assert.0
end.
)
NB. Exact explicit snapshot, 2m row / 2GiB J guard retained from acceptance.
open=:3 :0
close''
if. (5=#y)*.('active'-:>{.y)*.dbavailable'' do.
 progress 'Opening the database-backed browser (a one-time index is built if needed)'
 dbopen y return.
end.
legacyrequired''
progress 'Loading SQLite metadata into J arrays'
d=: (y,2000000;2147483648;cancelpath) conew 'cataloguearray'
progress 'Loaded ',(":n__d),' records in ',(":loadseconds__d),' seconds',cachenote__d,'; preparing snapshot'
scopeprefix=:''
if. kind__d-:'active' do.
 db=.db__d
 scopeprefix=:>{.sqlexec__db 'SELECT relative_root FROM scan_scope WHERE scope_id=',quote scope__d
 if. #scopeprefix do. scopeprefix=:scopeprefix,'/' end.
end.
exacttotals=:''
provenance__d''
)
progress=:3 :0
if. #cancelpath do.
 NB. no dependency on the legacy utilities (absent when the J data/sqlite addon is missing)
 y fwrite ((>:cancelpath i: '/'){.cancelpath),'progress.txt'
end.
)
number=:3 :0
assert. (#y)>0
assert. *./y e.'0123456789'
value=.0".y
assert. (3!:0 value)e.1 4
value
)
datebound=:3 :0
'ok value'=.parsetime y
assert. ok
value
)
NB. Folder membership uses engine pooled containing directories, no full path copies.
folderselection=:3 :0
'dir recursive'=.y
mask=.dirpool__d = <dir
if. recursive do.
 if. 0=#dir do. all__d'' return. end.
 prefix=.dir,'/'
 mask=.mask+.(<prefix)-:&> (#prefix){.&.>dirpool__d
end.
maskselection__d dircodes__d e.I.mask
)
humanbytes=:3 :0
if. y<1024 do. (":y),' B' return. end.
unit=.4<.<.1024^.y
text=.,(0j2 ": y%1024^unit)
text,' ',unit{::'B';'KiB';'MiB';'GiB';'TiB'
)

exacttotal=:3 :0
'count bytes unknown'=.y
(":count),' file records; ',(":bytes),' logical bytes; ',(":unknown),' unknown sizes'
)
formattotal=:3 :0
'count bytes unknown'=.y
noun=.'file records'
(":count),' ',noun,'; ',(humanbytes bytes),' logical size; ',(":unknown),' unknown sizes'
)
stamp=:3 :0
if. -.y{timeknown__d do. 'Unknown' return. end.
seconds=.<.(y{mtimes__d)%1000000000
text=.19{.isotimestamp (1 tsrep (tsrep 1970 1 1 0 0 0)+1000*seconds)
text,((kind__d-:'active'){::' (legacy wall time)';' UTC')
)
NB. y: dir;recursive;name;extension;min bytes;max bytes;from date;to date;state;sort;descending;page;hide-system.
NB. Optional final argument selects 100/500/1000 rows; legacy callers default to 100.
NB. Returns GUI strings and one page; numeric work stays in this J model/engine.
query=:3 :0
pathtext=:''
if. 15=#y do.
 pathtext=:>{:y
 y=.}:y
end.
if. dbmode do. dbquery y return. end.
assert. #d
queryclock=.phaseclock=.6!:1''
pagesize=.100
if. 14=#y do.
 pagesize=.>{:y
 y=.}:y
end.
assert. pagesize e.100 500 1000
'dir recursive name extension low high start finish state sort descending page hidesystem'=.y
progress 'Filtering recorded metadata'
assert. (page>:0)*.page=<.page
direct=.folderselection dir;0
combined=.folderselection dir;1
descendants=.combined exclude__d direct
if. recursive do. selected=.combined else. selected=.direct end.
'folder selections' logtime phaseclock
phaseclock=.6!:1''
if. #name do. selected=.selected intersect__d namecontains__d name end.
if. #extension do.
 if. '.'~:{.extension do. extension=. '.',extension end.
 selected=.selected intersect__d extensionis__d extension
end.
if. (#low)+#high do.
 lo=.0
 hi=.9223372036854775807
 if. #low do. lo=.number low end.
 if. #high do. hi=.number high end.
 selected=.selected intersect__d sizerange__d lo,hi
end.
if. (#start)+#finish do.
 lo=._9223372036854775808
 hi=.9223372036854775807
 if. #start do. lo=.datebound start end.
 if. #finish do.
  hi=.datebound finish
  assert. hi<:9223285636854775808
  hi=.hi+86399999999999
 end.
 selected=.selected intersect__d modifiedrange__d lo,hi
end.
if. #state do. selected=.selected intersect__d stateis__d state end.
if. hidesystem do.
 allowed=.#dirpool__d
 mask=.allowed$1
 paths=.tolower each (<scopeprefix),each dirpool__d ,each <'/'
 for_prefix.'windows/';'program files/';'program files (x86)/';'programdata/';'$recycle.bin/';'system volume information/' do.
  pre=.>prefix
  mask=.mask*.-.(<pre)-:&> (#pre){.&.>paths
 end.
 selected=.selected intersect__d maskselection__d dircodes__d e.I.mask
end.
'filtering' logtime phaseclock
phaseclock=.6!:1''
ids=.indices__d selected
progress 'Sorting ',(":#ids),' selected records'
select. sort
NB. Stage 9: sort by integer pool ranks (same order as sorting the strings; equal names share a rank).
case. 'Filename' do. keys=.namepoolrank__d{~ids{namecodes__d
case. 'Folder' do. keys=.dirpoolrank__d{~ids{dircodes__d
case. 'Size' do. keys=.ids{sizes__d
case. 'Modified' do. keys=.ids{mtimes__d
case. 'State' do. keys=.statepoolrank__d{~ids{statecodes__d
case. do. assert.0
end.
if. descending do. ids=.ids{~\:keys else. ids=.ids{~/:keys end.
'sorting' logtime phaseclock
phaseclock=.6!:1''
remaining=.(pagesize*page)}.ids
pageids=.(pagesize<.#remaining){.remaining
rows=.(0,5)$a:
for_id.pageids do.
 id=.>id
 size=.'Unknown'
 if. id{sizeknown__d do. size=.humanbytes id{sizes__d end.
 dirname=.>(id{dircodes__d){dirpool__d
 if. 0=#dirname do. dirname=.'(root)' end.
 row=.(>(id{namecodes__d){namepool__d);dirname;size;(stamp id);>(id{statecodes__d){statepool__d
 rows=.rows,row
end.
'page formatting' logtime phaseclock
phaseclock=.6!:1''
progress 'Grouping immediate child folders (including descendant records)'
NB. Group only children of the displayed folder. Never construct the entire
NB. recursive tree before displaying files; eager treefolders has costly
NB. repeated appends on real catalogues with many distinct directory names.
'names counts bytes'=.folders__d combined
prefix=.dir,((0<#dir)#'/')
keep=.(#&>names)>#dir
names=.keep#names
tails=.(#prefix)}.&.>names
childnames=.(<prefix),each ({.~ i.&'/') each tails
children=.~.childnames
childcounts=.childnames +//.keep#counts
childbytes=.childnames exactsum/.keep#bytes
order=./: ciranks children
children=.order{children
childcounts=.order{childcounts
childbytes=.order{childbytes
childrows=.(0,3)$a:
for_i.i.#children do.
 guard__d''
 childrows=.childrows,(>i{children);(":i{childcounts);":i{childbytes
end.
children=.childrows
'child folder grouping' logtime phaseclock
phaseclock=.6!:1''
displaydir=.dir
if. 0=#displaydir do. displaydir=.'(root)' end.
totaltext=.'Folder ',displaydir,' (all filters ignored) | Direct: ',(formattotal totals__d direct),' | Descendants only: ',(formattotal totals__d descendants),' | Combined: ',formattotal totals__d combined
selectiontext=.'Filtered (all pages): ',(formattotal totals__d selected),' | Displayed page ',(":>:page),': ',formattotal totals__d 'rows' selection__d pageids
exacttotals=:'Direct: ',(exacttotal totals__d direct),LF,'Descendants only: ',(exacttotal totals__d descendants),LF,'Combined: ',(exacttotal totals__d combined),LF,'Filtered (all pages): ',(exacttotal totals__d selected),LF,'Displayed page: ',(exacttotal totals__d 'rows' selection__d pageids),LF
coverage=.'Recorded status: ',scanstatus__d,' | ',(":errors__d),' scan errors | Unobserved is not missing. Logical bytes are not disk allocation.'
if. kind__d-:'archive' do. coverage=.coverage,' Historical coverage unknown; refresh uses a separately established baseline.' end.
if. kind__d-:'active' do.
 coverage=.coverage,' Last-known sizes include missing/unknown records.'
 'h cov'=.coverage__d
 for_i.i.#0{::cov do.
  coverage=.coverage,' | ',(>i{0{::cov),': ',":i{1{::cov
 end.
end.
'totals and coverage' logtime phaseclock
'query total' logtime queryclock
(<rows),(<children),(<totaltext),(<selectiontext),(<coverage),(<pageids),(<#ids),<provenance__d''
)
errors=:3 :0
if. dbmode do. dberrors'' return. end.
db=.db__d
if. kind__d-:'active' do.
 sql=.'SELECT relative_path,operation,code,message FROM scan_error WHERE scan_id=',(quote scan__d),' ORDER BY relative_path LIMIT 100'
else.
 sql=.'SELECT path,error FROM scan_errors WHERE scan_id=',scan__d,' ORDER BY path LIMIT 100'
end.
'headers cols'=.sqlread__db sql
text=.'Recorded scan status: ',scanstatus__d,'; total recorded errors: ',(":errors__d),LF
for_i.i.#0{::cols do.
 for_c.cols do. text=.text,(>i{>c),' | ' end.
 text=.text,LF
end.
text
)
detail=:3 :0
if. dbmode do. dbdetail y return. end.
NB. Retrieve complete recorded metadata by engine row index and pinned snapshot.
'h cols'=.details__d (,y);0;1
result=.'Catalogue: ',kind__d,'; source UUID: ',source__d,'; scan: ',scan__d,LF
if. kind__d-:'archive' do. result=.result,'Source UUID is session-only; historical device identity is not invented.',LF end.
for_i.i.#h do.
 value=.>{.>i{cols
 if. -. (3!:0 value)e.2 131072 262144 do. value=.":value end.
 result=.result,(>i{h),': ',value,LF
end.
result=.result,LF,'Exact logical byte totals for the displayed query:',LF,exacttotals,LF,'Snapshot provenance:',LF
p=.provenance__d''
for_i.i.#p do.
 value=.(<i,1){::p
 if. -. (3!:0 value)e.2 131072 262144 do. value=.,":value end.
 result=.result,((<i,0){::p),': ',value,LF
end.
result
)
cocurrent 'base'
