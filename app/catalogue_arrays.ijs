NB. Stage 4B: independent read-only SQLite -> J column arrays, no GUI/JHS.
stage4b_script_marker_z_=: 0
stage4b_script_z_=: > (4!:4 <'stage4b_script_marker_z_'){4!:3''
require 'data/sqlite'
load stage4b_script_z_ rplc 'catalogue_arrays.ijs';'catalogue_array_utils.ijs'
cataloguearray_source_z_=: stage4b_script_z_
4!:55 <'stage4b_script_z_'
4!:55 <'stage4b_script_marker_z_'
coclass 'cataloguearray'
coinsert 'cataloguearrayutils'

NB. Constructor: kind;database;source UUID;scope UUID;scan;max rows;J budget;cancel path.
create=: 3 : 0
coinsert 'cataloguearrayutils'
loadstart=.6!:1''
'kind database source scope scan maxrows budget cancelpath'=: y
requestedsource=.source
assert. (<kind) e. 'archive';'active'
assert. IF64
assert. (maxrows>0)*.budget>0
db=: (database;'readonly nowal') conew 'psqlite'
opened=:1
cachehit=:0
cachenote=:''
cachestatus=:'not used'
cacheloadseconds=:0
cachesaveseconds=:0
cachebytes=:0
loaded=:0
sparsecounter=:0
sparsenames=:0$a:
try.
  sqlcmd__db 'PRAGMA query_only=ON'
  sqlcmd__db 'PRAGMA trusted_schema=OFF'
  sqlcmd__db 'BEGIN'
  if. kind-:'active' do.
    assert. 1145263666={.sqlexec__db 'PRAGMA application_id'
    assert. 2={.sqlexec__db 'SELECT DISTINCT schema_version FROM inventory'
    metaclock=.6!:1''
    ss=. 'SELECT s.inventory_id,s.volume_id,m.computer_id,s.scope_id,s.status,s.counts FROM scan s JOIN mount m USING(mount_id) WHERE s.scan_id=',(quote scan),' AND s.scope_id=',quote scope
    'h meta'=.sqlread__db ss
    assert. 1=#0{::meta
    source=: >{.0{::meta
    assert. (0=#requestedsource)+.requestedsource-:source
    volume=: >{.1{::meta
    computer=: >{.2{::meta
    scanstatus=: >{.4{::meta
    scancounts=: >{.5{::meta
    assert. (<scanstatus)e.'completed';'partial';'cancelled';'failed'
    drives=:sqlexec__db 'SELECT drive_id FROM volume_extent WHERE volume_id=',quote volume
    coverage=: sqlread__db 'SELECT outcome,count(*) AS n FROM scan_coverage WHERE scan_id=',(quote scan),' GROUP BY outcome'
    errors=: {.sqlexec__db 'SELECT count(*) FROM scan_error WHERE scan_id=',quote scan
    timebasis=: 'utc_unix_ns'
    from=: 'observation o NOT INDEXED JOIN file_version v USING(version_id)'
    where=: 'o.scan_id=',quote scan
    keycolumn=: 'o.rowid'
    columns=: 'o.rowid,CAST(o.path_id AS BLOB),CAST(o.version_id AS BLOB),CAST(o.spelling AS BLOB),v.size,v.mtime_ns,CAST(o.state AS BLOB)'
    'active snapshot metadata' logtime metaclock
    metaclock=.6!:1''
    NB. Stage 9A: the former full validation join (a second pass of random file_version probes) is gone.
    NB. n is the observation count from the primary-key index; loadactive checks every row's size/time
    NB. integrity during retrieval and re-fetches anything the aligned join cannot match exactly.
    n=: {.sqlexec__db 'SELECT count(*) FROM observation o WHERE ',where
  else.
    assert. *./validuuid source
    assert. (#scan)>0
    assert. *./scan e.'0123456789'
    assert. 1={.sqlexec__db 'SELECT count(*) FROM scans WHERE scan_id=',scan
    scan=: ":{.sqlexec__db 'SELECT scan_id FROM scans WHERE scan_id=',scan
    volume=:''
    computer=:''
    scope=:''
    drives=:0$a:
    timebasis=: 'legacy_wall_ns'
    statuscols=.sqlexec__db 'SELECT coalesce(completed,'''') FROM scans WHERE scan_id=',scan
    scanstatus=: 'legacy_unknown'
    if. #>{.statuscols do. scanstatus=:'legacy_completed_recorded' end.
    errors=: {.sqlexec__db 'SELECT count(*) FROM scan_errors WHERE scan_id=',scan
    coverage=: 0$a:
    from=: 'files f NOT INDEXED'
    where=: 'f.scan_id=',scan
    keycolumn=: 'f.rowid'
    columns=: 'f.rowid,CAST(f.relative_path AS BLOB),CAST(coalesce(f.filename,'''') AS BLOB),coalesce(f.size_bytes,0),f.size_bytes IS NOT NULL,CAST(coalesce(f.modified,'''') AS BLOB),CAST(coalesce(f.extension,'''') AS BLOB),f.extension IS NOT NULL'
    assert. 0={.sqlexec__db 'SELECT count(*) FROM files f WHERE ',where,' AND size_bytes IS NOT NULL AND (typeof(size_bytes)!=''integer'' OR size_bytes<0)'
    assert. 0={.sqlexec__db 'SELECT count(*) FROM files f WHERE ',where,' AND (filename IS NULL OR relative_path IS NULL)'
  end.
  if. kind-:'active' do.
    'active observation count' logtime metaclock
  else.
    countclock=.6!:1''
    n=: {.sqlexec__db 'SELECT count(*) FROM ',(from rplc ' NOT INDEXED';''),' WHERE ',where
    'snapshot row count' logtime countclock
  end.
  assert. n<:maxrows
  assert. (n*((kind-:'active'){400 800))<:budget
  initarrays ''
  'sqlite validation/count' logtime loadstart
  sqlseconds=:0
  arrayseconds=:0
  obscount=: n
  if. kind-:'active' do.
    cachereason=. 'disabled'
    if. cacheenabled '' do.
      cacheclock=.6!:1''
      cachereason=. loadcache ''
      if. #cachereason do.
        n=: obscount
        initarrays ''
      else.
        cachehit=:1
        cachestatus=:'hit'
        cachenote=:' (from local cache)'
        cacheloadseconds=: (6!:1'')-cacheclock
        sqlseconds=:0
        arrayseconds=:0
        'cache restore' logtime cacheclock
      end.
    end.
    if. -.cachehit do. loadactive '' end.
  else.
    last=. 0
    start=.6!:1''
    while. (#lookup)<n do.
      guard''
      boundary=.''
      if. #lookup do. boundary=.' AND ',keycolumn,'>',(":last) rplc '_';'-' end.
      phaseclock=.6!:1''
      'h c'=. sqlread__db 'SELECT ',columns,' FROM ',from,' WHERE ',where,boundary,' ORDER BY ',keycolumn,' LIMIT 10000'
      sqlseconds=:sqlseconds+(6!:1'')-phaseclock
      phaseclock=.6!:1''
      ids=.0{::c
      assert. 0<#ids
      last=.{:ids
      rawpaths=.1{::c
      paths=.normalizepath each rawpaths
      prefixes=.rawprefix each rawpaths
      rawprefixpool=:~.rawprefixpool,prefixes
      rawprefixcodes=:rawprefixcodes,rawprefixpool i.prefixes
      nm=.2{::c
      sz=.3{::c
      nk=.0~:4{::c
      rawtime=.5{::c
      unique=.~.rawtime
      parsed=.parsetime each unique
      ix=.unique i.rawtime
      tk=.ix{>0{::each parsed
      tm=.ix{>1{::each parsed
      ex=.6{::c
      ek=.0~:7{::c
      st=.(#sz)#<'legacy_unknown'
      assert. (3!:0 sz)e.1 4
      assert. (3!:0 tm)e.1 4
      assert. *./sz>:0
      leaves=.basename each paths
      dirs=.dirname each paths
      namepool=:~.namepool,nm,leaves
      dirpool=:~.dirpool,dirs
      extpool=:~.extpool,ex
      statepool=:~.statepool,st
      lookup=:lookup,ids
      namecodes=:namecodes,namepool i.nm
      leafcodes=:leafcodes,namepool i.leaves
      dircodes=:dircodes,dirpool i.dirs
      extcodes=:extcodes,extpool i.ex
      statecodes=:statecodes,statepool i.st
      sizes=:sizes,sz
      mtimes=:mtimes,tm
      sizeknown=:sizeknown,nk
      timeknown=:timeknown,tk
      extknown=:extknown,ek
      arrayseconds=:arrayseconds+(6!:1'')-phaseclock
    end.
  end.
  guard''
  if. -.cachehit do.
    buildranks ''
    if. (kind-:'active') *. cacheenabled '' do.
      cachestatus=:'miss: ',cachereason
      cacheclock=.6!:1''
      savecache ''
      cachesaveseconds=: (6!:1'')-cacheclock
      cachenote=:' (cache refreshed)'
      'cache write' logtime cacheclock
    end.
  end.
  guard''
  'SQLite retrieval (includes addon conversion)' logtime (6!:1'')-sqlseconds
  'J array construction' logtime (6!:1'')-arrayseconds
  'engine open total' logtime loadstart
  loaded=:1
  loadseconds=: (6!:1'')-loadstart
catch.
  smoutput 13!:12''
  sqlclose__db''
  opened=:0
  codestroy''
  assert.0
catcht.
  smoutput sqlerror__db''
  sqlclose__db''
  opened=:0
  codestroy''
  assert.0
end.
)
NB. Stage 9A active-format loader (replaces the former validation join + per-batch pooling).
NB.  * One retrieval joins file_version BY ROWID and requires version_id equality (exact check).
NB.    Any row that join cannot match, or whose size/time fail the integrity test, is re-fetched with the
NB.    accepted inner join (v.version_id=o.version_id); rows with no version are dropped exactly as before.
NB.  * Size must be a non-negative integer and mtime an integer: tested per row in the same retrieval.
NB.  * Each batch is split and dictionary-coded locally; the global pools are merged once at the end in
NB.    first-appearance order, so every array is identical to the accepted per-batch pooling.
loadactive=: 3 : 0
observed=. n
if. 0=observed do. i.0 0 return. end.
select=. 'SELECT o.rowid,CAST(o.path_id AS BLOB),CAST(o.version_id AS BLOB),CAST(o.spelling AS BLOB),coalesce(v.size,-1),coalesce(v.mtime_ns,0),CASE o.state WHEN ''new'' THEN 0 WHEN ''changed'' THEN 1 WHEN ''unchanged'' THEN 2 WHEN ''missing'' THEN 3 WHEN ''unknown'' THEN 4 ELSE 99 END,(typeof(v.size)=''integer'' AND v.size>=0 AND typeof(v.mtime_ns)=''integer'') FROM '
aligned=. 'observation o NOT INDEXED LEFT JOIN file_version v ON v.rowid=o.rowid AND v.version_id=o.version_id'
ap=. pp=. vp=. zp=. tp=. cp=. unp=. ncp=. udp=. dcp=. 0$a:
last=. _1
while. 1 do.
  guard''
  phaseclock=.6!:1''
  'h c'=. sqlread__db select,aligned,' WHERE ',where,' AND o.rowid>',((":last) rplc '_';'-'),' ORDER BY o.rowid LIMIT 10000'
  sqlseconds=:sqlseconds+(6!:1'')-phaseclock
  phaseclock=.6!:1''
  ids=.0{::c
  if. 0=#ids do. break. end.
  last=.{:ids
  bad=.I. 0 = 7{::c
  if. #bad do.
    keys=.}. ; (',' , ":) each <"0 bad{ids
    refetch=.6!:1''
    'h2 c2'=. sqlread__db select,from,' WHERE ',where,' AND o.rowid IN (',keys,') ORDER BY o.rowid'
    sqlseconds=:sqlseconds+(6!:1'')-refetch
    good=.I. 1 = 7{::c
    if. (0<#c2) *. 0 < #>0{c2 do.
      assert. *./ 1 = 7{::c2
      c=.((good&{)&.> c) ,&.> c2
    else.
      c=.(good&{)&.> c
    end.
    c=.((/: 0{::c)&{)&.> c
    ids=.0{::c
  end.
  ap=.ap,<ids
  pp=.pp,<1{::c
  vp=.vp,<2{::c
  'nm dr'=.splitpaths 3{::c
  un=.~.nm
  ud=.~.dr
  unp=.unp,<un
  ncp=.ncp,<un i.nm
  udp=.udp,<ud
  dcp=.dcp,<ud i.dr
  zp=.zp,<4{::c
  tp=.tp,<5{::c
  cp=.cp,<6{::c
  arrayseconds=:arrayseconds+(6!:1'')-phaseclock
end.
guard''
phaseclock=.6!:1''
lookup=: ; ap
n=: #lookup
assert. n<:observed
stablekeys=: ; pp
versions=: ; vp
sizes=: ; zp
mtimes=: ; tp
NB. Release the batch accumulators now: they duplicate the arrays just built.
ap=. pp=. vp=. zp=. tp=. 0$a:
assert. (3!:0 sizes)e.1 4
assert. (3!:0 mtimes)e.1 4
assert. *./sizes>:0
cu=.; unp
namepool=: ~. cu
namecodes=: (namepool i. cu) {~ ; ncp +&.> 0, }: +/\ # &> unp
leafcodes=: namecodes
cu=. unp=. ncp=. 0$a:
cd=.; udp
dirpool=: ~. cd
dircodes=: (dirpool i. cd) {~ ; dcp +&.> 0, }: +/\ # &> udp
cd=. udp=. dcp=. 0$a:
guard''
ex=.extname each namepool
extpool=: ~. ex
extcodes=: (extpool i. ex) {~ namecodes
sc=.; cp
cp=. 0$a:
assert. *./ sc < 5
u=.~. sc
statepool=: u { 'new';'changed';'unchanged';'missing';'unknown'
statecodes=: u i. sc
sizeknown=: timeknown=: extknown=: n $ 1
arrayseconds=:arrayseconds+(6!:1'')-phaseclock
i.0 0
)

NB. ---- Stage 9: array reset, sort ranks and the optional disposable cache ---------------------------------
initarrays=: 3 : 0
lookup=: i.0
stablekeys=:0$a:
versions=:0$a:
namepool=:0$a:
dirpool=:0$a:
extpool=:0$a:
statepool=:0$a:
rawprefixpool=:0$a:
rawprefixcodes=:i.0
namecodes=:leafcodes=:dircodes=:extcodes=:statecodes=:sizes=:mtimes=:i.0
sizeknown=:timeknown=:extknown=:0$0
namepoolrank=:dirpoolrank=:statepoolrank=:i.0
nameblob=:''
nameblobstart=:i.0
i.0 0
)
NB. Rank of every pool entry. Sorting rows by pool rank gives exactly the order of sorting the strings (equal strings
NB. share a code and therefore a rank, so ties keep their original, stable order). r8: file and folder names rank
NB. case-insensitively (see ciranks in catalogue_array_utils.ijs); states keep byte order.
buildranks=: 3 : 0
namepoolrank=: ciranks namepool
dirpoolrank=: ciranks dirpool
statepoolrank=: /:/: statepool
i.0 0
)

NB. Binary cache of the loaded arrays. OPTIONAL and DISPOSABLE: SQLite is always the authority, any cache problem
NB. means "load from SQLite", and it is only used when DRIVE_CATALOGUE_CACHE names a directory.
NB. Layout: array blobs (3!:1), footer (identity + 'TABLE' + name/offset/length/SHA-1 lines), 12-char footer length,
NB. 15-char end marker. The file is written under a unique temporary name and renamed, so a reader never sees a
NB. partial cache. Active-format snapshots only.
CACHEMAGIC=: 'DCCACHE-END-001'
CACHEFORMAT=: 'dcc3'
CACHEKEEP=: 3
CACHED=: ;:'lookup stablekeys versions namepool dirpool extpool statepool rawprefixpool rawprefixcodes namecodes leafcodes dircodes extcodes statecodes sizes mtimes sizeknown timeknown extknown namepoolrank dirpoolrank statepoolrank'
sha=: 128!:6
cachedirectory=: 3 : 0
r=. 2!:5 'DRIVE_CATALOGUE_CACHE'
if. 2=3!:0 r do. r rplc '\';'/' else. '' end.
)
cacheenabled=: 3 : '0 < # cachedirectory '''''
cachefile=: 3 : '(cachedirectory ''''),''/'',(sha database),''-'',(sha scan),''.dcc'''
NB. Everything that could make the arrays different: loader source, J version, SQLite file header and size,
NB. WAL size, scan identity/status/counts, observation count and rowid range.
identity=: 3 : 0
header=. 1!:11 database;0 100
hex=. ,'0123456789abcdef' {~ 16 16 #: a.i.header
wal=. 0
if. fexist database,'-wal' do. wal=. 1!:4 <database,'-wal' end.
'h r'=. sqlread__db 'SELECT min(o.rowid),max(o.rowid) FROM observation o WHERE ',where
files=. cataloguearray_source_z_;(cataloguearray_source_z_ rplc 'catalogue_arrays.ijs';'catalogue_array_utils.ijs')
engine=. sha ; fread each files
rowids=. (":;0{::r),' ',":;1{::r
lines=. <'format=',CACHEFORMAT
lines=. lines,('engine=',engine);('j=',9!:14'');('dbheader=',hex);('dbsize=',":1!:4 <database);('wal=',":wal)
lines=. lines,('scan=',scan);('scope=',scope);('status=',scanstatus);('counts=',scancounts)
lines=. lines,('observed=',":obscount);<'rowids=',rowids
; lines ,each LF
)
tempname=: 3 : 0
pid=. 0
try. pid=. 'kernel32 GetCurrentProcessId > i' cd '' catch. end.
(cachefile ''),'.',(":pid),'.',(":<.1e6*6!:1''),'.tmp'
)
savecache=: 3 : 0
file=. cachefile ''
tmp=. tempname ''
try.
  try. 1!:5 <cachedirectory '' catch. end.
  table=. ''
  offset=. 0
  for_nm. CACHED do.
    name=. >nm
    blob=. 3!:1 ". name
    len=. #blob
    table=. table,name,' ',(":offset),' ',(":len),' ',(sha blob),LF
    blob fappend tmp
    offset=. offset+len
  end.
  footer=. (identity ''),'TABLE',LF,table
  footer fappend tmp
  (12 ": #footer) fappend tmp
  CACHEMAGIC fappend tmp
  cachebytes=: 1!:4 <tmp
  if. fexist file do. ferase file end.
  assert. 1 = file frename tmp
  prunecache file
catch.
  cachestatus=: cachestatus,' (cache not saved: ',(13!:12''),')'
  cachebytes=: 0
  try. if. fexist tmp do. ferase tmp end. catch. end.
end.
i.0 0
)
NB. y: the cache file just written. It is always kept (timestamps have one-second resolution, so ranking it with
NB. the others could tie); of the remaining caches the newest CACHEKEEP-1 stay. Temporaries abandoned for more than
NB. a day are removed; a younger one may belong to a live writer and is left alone.
prunecache=: 3 : 0
try.
  dir=. cachedirectory ''
  day=. 3 : '(372*0{y)+(31*1{y)+2{y'
  today=. day 3{.6!:0 ''
  just=. (>: y i: '/') }. y
  listing=. 1!:0 <dir,'/*.dcc'
  if. #listing do. listing=. listing #~ -. (0{"1 listing) = <just end.
  if. #listing do.
    order=. \: > 1{"1 listing
    old=. (CACHEKEEP-1) }. order { listing
    for_e. old do. try. ferase <dir,'/',>0{e catch. end. end.
  end.
  stale=. 1!:0 <dir,'/*.tmp'
  for_e. stale do.
    if. 1 < today - day 3{. >1{e do. try. ferase <dir,'/',>0{e catch. end. end.
  end.
catch.
end.
i.0 0
)
NB. Returns '' when the arrays were restored and verified, otherwise the reason the cache was not used.
loadcache=: 3 : 0
try.
  file=. cachefile ''
  if. -. fexist file do. 'absent' return. end.
  size=. 1!:4 <file
  if. size < 64 do. 'file too short' return. end.
  tail=. 1!:11 file;(size-27),27
  if. -. CACHEMAGIC -: 12}.tail do. 'end marker missing (truncated or foreign file)' return. end.
  flen=. 0 ". 12{.tail
  if. (flen < 20) +. flen > size-27 do. 'footer length invalid' return. end.
  footer=. 1!:11 file;(size-27+flen),flen
  cut=. 1 i.~ ('TABLE',LF) E. footer
  if. cut = #footer do. 'footer has no table' return. end.
  stored=. cut {. footer
  mine=. identity ''
  if. -. stored -: mine do.
    a=. <;._2 stored
    b=. <;._2 mine
    which=. ''
    for_i. i.(#a) <. #b do. if. 0 = (i{a) -: i{b do. which=. which,((*#which)#','),;{.<;._1 '=',>i{b end. end.
    'identity mismatch (',which,')' return.
  end.
  rows=. (<;._1 @ (' '&,)) each <;._2 (cut + 6) }. footer
  lens=. 0 ". > (2&{::) each rows
  offs=. 0 ". > (1&{::) each rows
  names=. (0&{::) each rows
  if. -. (size-27+flen) = +/ lens do. 'size mismatch' return. end.
  if. -. offs -: 0, }: +/\ lens do. 'offset table invalid' return. end.
  if. -. names -: CACHED do. 'array list differs' return. end.
  NB. Stage every array before assigning any, so a failure can never leave a half-restored engine.
  staged=. 0$a:
  for_i. i.#names do.
    guard ''
    blob=. 1!:11 file;(i{offs),i{lens
    if. -. (sha blob) -: > 3 {:: > i{rows do. 'checksum mismatch in ',>i{names return. end.
    staged=. staged,<3!:2 blob
  end.
  for_i. i.#names do. (>i{names)=: >i{staged end.
  staged=. 0$a:
  n=: #lookup
  guard ''
  samplecheck ''
catch.
  'error while restoring: ',13!:12''
end.
)
NB. 256 rows, spread deterministically over the snapshot, are re-read from SQLite and compared with the cache.
samplecheck=: 3 : 0
if. -. n = obscount do. 'row count differs from the snapshot' return. end.
k=. 256 <. n
idx=. ~. /:~ 0,(n-1),n | 7919 * 1+i.k
ids=. idx { lookup
'h c'=. sqlread__db 'SELECT o.rowid,CAST(o.spelling AS BLOB),v.size,v.mtime_ns FROM observation o JOIN file_version v USING(version_id) WHERE o.rowid IN (',(}.;(',',":) each <"0 ids),') ORDER BY o.rowid'
if. -. (#idx) = #0{::c do. 'sample rows missing from SQLite' return. end.
pos=. lookup i. 0{::c
nm=. (pos{namecodes){namepool
dr=. (pos{dircodes){dirpool
full=. (dr ,each (0<#&> dr) # each '/') ,each nm
if. -. full -: 1{::c do. 'sample spelling mismatch' return. end.
if. -. (pos{sizes) -: 2{::c do. 'sample size mismatch' return. end.
if. -. (pos{mtimes) -: 3{::c do. 'sample mtime mismatch' return. end.
''
)

destroy=:3 :0
if. opened do. sqlclose__db'' end.
opened=:0
codestroy''
)
guard=:3 :0
if. (7!:0'')>:budget do.
  laststop=:'J allocation budget exceeded'
  assert.0
end.
if. #cancelpath do.
  if. fexist cancelpath do.
    laststop=:'Cancellation requested'
    assert.0
  end.
end.
1
)
provenance=:3 :0
labels=.;:'kind database source volume computer scope scan scanstatus timebasis coverage errors drives records'
values=.kind;database;source;volume;computer;scope;scan;scanstatus;timebasis
values=.values,(<coverage),(<errors),(<drives),<n
labels,.values
)
recordids=:3 :0
guard''
ids=.integer y
assert. *./(ids>:0)*.ids<n
if. kind-:'active' do.
 keys=.ids{stablekeys
else.
 keys=.((ids{rawprefixcodes){rawprefixpool),each (ids{leafcodes){namepool
end.
source;scan;<keys
)

NB. Selections: locale owner; representation; data. Rows are sorted unique int64.
selection=:4 :0
guard''
ids=./:~~.,integer y
assert. *./(ids>:0)*.ids<n
representation=.x
if. representation-:'auto' do.
  representation=.((8*#ids)<n){::'dense';'rows'
end.
select. representation
case. 'rows' do. values=.ids
case. 'dense' do. values=.1 ids}n$0
case. 'sparse' do. storesparse $.1 ids}n$0 return.
case. do. assert.0
end.
(>coname'');representation;<values
)
storesparse=:3 :0
sparsecounter=:>:sparsecounter
name=.'sparse_',":sparsecounter
(name)=:y
sparsenames=:sparsenames,<name
(>coname'');'sparse';<name
)
unpack=:3 :0
guard''
'owner representation values'=.y
assert. owner-:>coname''
representation;<values
)
release=:3 :0
'owner representation value'=.y
assert. owner-:>coname''
if. representation-:'sparse' do.
  assert. (<value)e.sparsenames
  4!:55 <value
  sparsenames=:sparsenames-.<value
end.
1
)
selectionbytes=:3 :0
'representation value'=.unpack y
if. representation-:'sparse' do.
  assert. (<value)e.sparsenames
  7!:5 <value
else.
  7!:5 <'value'
end.
)
indices=:3 :0
'representation values'=.unpack y
if. representation-:'rows' do. values return. end.
if. representation-:'sparse' do.
  assert. (<values)e.sparsenames
  values=. ".values
end.
I.$.^:_1 values
)
maskselection=:3 :0
guard''
assert. (3!:0 y)=1
assert. n=#y
if. (8*+/y)<n do. 'rows' selection I.y else. (>coname'');'dense';<y end.
)
all=:3 : 'maskselection n$1'
empty=:3 : '''rows'' selection i.0'
convert=:4 : 'x selection indices y'
combine=:4 :0
'operation right'=.y
'lk lv'=.unpack x
'rk rv'=.unpack right
if. (lk-:rk)*.-.lk-:'rows' do.
  if. lk-:'sparse' do.
    assert. *./(lv;rv)e.sparsenames
    lv=.".lv
    rv=.".rv
  end.
  select. operation
  case. 'and' do. value=.lv*.rv
  case. 'or' do. value=.lv+.rv
  case. 'except' do. value=.lv*.-.rv
  end.
  if. lk-:'sparse' do. storesparse value else. (>coname'');lk;<value end.
else.
  a=.indices x
  b=.indices right
  select. operation
  case. 'and' do. value=.a#~a e.b
  case. 'or' do. value=./:~~.a,b
  case. 'except' do. value=.a-.b
  end.
  'rows' selection value
end.
)
adaptive=:4 :0
'operation right'=.y
'lk lv'=.unpack x
'rk rv'=.unpack right
if. (lk-:'rows')*.rk-:'dense' do.
 select. operation
 case. 'and' do. 'rows' selection lv#~lv{rv
 case. 'except' do. 'rows' selection lv#~-.lv{rv
 case. 'or' do. (>coname'');'dense';<1 lv}rv
 end.
elseif. (lk-:'dense')*.rk-:'rows' do.
 select. operation
 case. 'and' do. 'rows' selection rv#~rv{lv
 case. 'except' do. (>coname'');'dense';<0 rv}lv
 case. 'or' do. (>coname'');'dense';<1 rv}lv
 end.
elseif. (operation-:'or')*.(lk-:'rows')*.(rk-:'rows')*.(8*(#lv)+#rv)>n do.
 a=.(>coname'');'dense';<1 lv}n$0
 b=.(>coname'');'dense';<1 rv}n$0
 a combine operation;<b
else.
 x combine operation;<right
end.
)
intersect=:4 : 'x adaptive ''and'';<y'
unite=:4 : 'x adaptive ''or'';<y'
exclude=:4 : 'x adaptive ''except'';<y'

NB. Matching is literal, case-sensitive UTF-8; pooled string tests run once/key.
nameis=:3 : 'maskselection namecodes=namepool i.<y'
NB. Flat-blob search: one LF-joined copy of the name pool is searched once and hits are mapped back to pool
NB. entries. Names never contain LF, so a needle without LF cannot match across two names. An empty needle or one
NB. containing LF keeps the original expression, so even its quirks are unchanged.
namecontains=:3 :0
needle=.,y
if. (0=#needle) +. LF e. needle do. maskselection namecodes e.I.+./&>(<y) E.&.>namepool return. end.
if. 0=#nameblob do.
  nameblob=: ; namepool ,each LF
  nameblobstart=: 0, }: +/\ >: # &> namepool
  nameblobshift=: 1 = 0 1 I. 1
end.
hits=.I. needle E. nameblob
if. 0=#hits do. maskselection namecodes e. i.0 return. end.
maskselection namecodes e. ~. <: nameblobstart I. hits + nameblobshift
)
extensionis=:3 : 'maskselection extknown*.extcodes=extpool i.<y'
stateis=:3 : 'maskselection statecodes=statepool i.<y'
computeris=:3 : 'maskselection n$computer-:y'
volumeis=:3 : 'maskselection n$volume-:y'
scopeis=:3 : 'maskselection n$scope-:y'
driveis=:3 : 'maskselection n$(<y)e.drives'
sizerange=:3 :0
'low high'=.integer y
assert.low<:high
maskselection sizeknown*.(sizes>:low)*.sizes<:high
)
modifiedrange=:3 :0
'low high'=.integer y
assert.low<:high
maskselection timeknown*.(mtimes>:low)*.mtimes<:high
)
paths=:3 :0
guard''
ids=.integer y
assert. *./(ids>:0)*.ids<n
dirs=.dircodes{~ids
leaves=.leafcodes{~ids
prefix=.dirs{dirpool
prefix=.slashdir each prefix
prefix ,each leaves{namepool
)
pathcontains=:3 :0
mask=.n$0
for_start.10000*i.>.n%10000 do.
  guard''
  ids=.start+i.10000<.n-start
  match=.+./&>(<y) E.&.>paths ids
  mask=.match ids}mask
end.
maskselection mask
)
totals=:3 :0
guard''
ids=.indices y
(#ids);(exactsum (ids#~ids{sizeknown){sizes);+/-.ids{sizeknown
)
extensions=:3 :0
ids=.indices y
known=.ids#~ids{extknown
codes=.known{extcodes
keys=.~.codes
(keys{extpool);(#/.~codes);(codes exactsum/.known{sizes);+/-.ids{extknown
)
sizedistribution=:3 :0
'sel bounds'=.y
assert. bounds-:/:~~.integer bounds
ids=.indices sel
ids=.ids#~ids{sizeknown
bucket=.+/"1 (ids{sizes)>:/bounds
counts=.(1+#bounds)$0
counts=.(#/.~bucket) (~.bucket)}counts
(i.1+#bounds);counts
)
duplicategroups=:3 :0
ids=.indices y
if. kind-:'active' do.
  present=.statecodes e.statepool i.'new';'changed';'unchanged'
  ids=.ids#~ids{present
end.
codes=.ids{namecodes
keys=.~.codes
counts=.#/.~codes
groups=.codes </.ids
keep=.I.counts>1
(<((keep{keys){namepool)),(<keep{counts),<keep{groups
)
duplicatecandidates=:3 :0
'names counts groups'=.duplicategroups y
if. 0=#groups do. empty'' return. end.
'rows' selection ;groups
)
largestfiles=:3 :0
'sel limit'=.y
assert. limit>:0
ids=.indices sel
ids=.ids#~ids{sizeknown
(limit<.#ids){.ids{~\:ids{sizes
)
folders=:3 :0
ids=.indices y
codes=.ids{dircodes
keys=.~.codes
(keys{dirpool);(#/.~codes);codes exactsum/. (ids{sizes)*ids{sizeknown
)
largestfolders=:3 :0
'sel limit'=.y
integer limit
assert.limit>:0
'names counts bytes'=.folders sel
order=.(limit<.#bytes){.\:bytes
(order{names);(order{counts);order{bytes
)
treefolders=:3 :0
'names counts bytes'=.folders y
parents=.0$a:
contributioncounts=.i.0
contributionbytes=.i.0
for_i.i.#names do.
 guard''
 lineage=.ancestors >i{names
 parents=.parents,lineage
 contributioncounts=.contributioncounts,(#lineage)#i{counts
 contributionbytes=.contributionbytes,(#lineage)#i{bytes
end.
(~.parents);(parents +//.contributioncounts);parents exactsum/.contributionbytes
)
largesttreefolders=:3 :0
'sel limit'=.y
integer limit
assert.limit>:0
'names counts bytes'=.treefolders sel
order=.(limit<.#bytes){.\:bytes
(order{names);(order{counts);order{bytes
)
NB. Ranked row-index input; <=100 results, query same pinned SQLite snapshot.
details=:3 :0
'ids page limit'=.y
ids=.integer ids
integer page,limit
assert. ids-:~.ids
assert. *./(ids>:0)*.ids<n
assert. (page>:0)*.(limit>:1)*.limit<:100
chosen=.limit{.(page*limit)}.ids
if. 0=#chosen do. 0$a: return. end.
keys=.chosen{lookup
sqlkeys=.;(',' , ":)each <"0 keys
sqlkeys=.(}.sqlkeys) rplc '_';'-'
if. kind-:'active' do.
  fields=.'o.rowid,CAST(o.path_id AS BLOB),CAST(o.file_id AS BLOB),CAST(o.version_id AS BLOB),CAST(o.spelling AS BLOB),v.size,v.mtime_ns,CAST(o.state AS BLOB),CAST(s.status AS BLOB),CAST(s.started_at AS BLOB),CAST(s.volume_id AS BLOB),CAST(m.computer_id AS BLOB),CAST(s.scope_id AS BLOB),v.birth_ns,v.attributes,v.mode,CAST(o.observed_at AS BLOB),CAST(s.scan_id AS BLOB),CAST(s.inventory_id AS BLOB),CAST(s.ended_at AS BLOB)'
    src=.'observation o NOT INDEXED JOIN file_version v USING(version_id) JOIN scan s USING(scan_id) JOIN mount m USING(mount_id)'
else.
  fields=.'f.rowid,CAST(f.relative_path AS BLOB),CAST(f.filename AS BLOB),f.size_bytes,CAST(f.modified AS BLOB),CAST(f.extension AS BLOB),CAST(f.category AS BLOB),CAST(f.created AS BLOB),f.scan_id'
  src=.from
end.
ordering=.' CASE ',keycolumn
for_i.i.#keys do. ordering=.ordering,' WHEN ',((":i{keys) rplc '_';'-'),' THEN ',":i end.
sqlread__db 'SELECT ',fields,' FROM ',src,' WHERE ',where,' AND ',keycolumn,' IN (',sqlkeys,') ORDER BY ',ordering,' END'
)

NB. Compare explicit snapshots; no cross-kind or unasserted source identity join.
compare=:3 :0
guard''
other=.y
assert. kind-:kind__other
assert. source-:source__other
assert. timebasis-:timebasis__other
if. kind-:'active' do.
  assert. volume-:volume__other
  assert. scope-:scope__other
  leftkeys=.stablekeys
  rightkeys=.stablekeys__other
else.
  dirs=.~.rawprefixpool,rawprefixpool__other
  names=.~.namepool,namepool__other
  leftkeys=.(rawprefixcodes{dirs i.rawprefixpool),.leafcodes{names i.namepool
  rightkeys=.(rawprefixcodes__other{dirs i.rawprefixpool__other),.leafcodes__other{names i.namepool__other
end.
keys=.~.leftkeys,rightkeys
li=.leftkeys i.keys
ri=.rightkeys i.keys
both=.I.(li<n)*.ri<n__other
labels=.(#keys)#<'unchanged'
labels=.(<'unobserved_right') (I.ri=n__other)}labels
labels=.(<'right_only') (I.li=n)}labels
if. #both do.
 l=.both{li
 r=.both{ri
 if. kind-:'active' do.
  changed=.(l{versions)~:r{versions__other
  commonnames=.~.namepool,namepool__other
  commondirs=.~.dirpool,dirpool__other
  spellingchanged=.((l{leafcodes){commonnames i.namepool)~:(r{leafcodes__other){commonnames i.namepool__other
  spellingchanged=.spellingchanged+.((l{dircodes){commondirs i.dirpool)~:(r{dircodes__other){commondirs i.dirpool__other
  labels=.(<'spelling_changed') (both#~spellingchanged*.-.changed)}labels
 else.
  changed=.((l{sizes)~:r{sizes__other)+.(l{mtimes)~:r{mtimes__other
  changed=.changed+.((l{namecodes){names i.namepool)~:(r{namecodes__other){names i.namepool__other
  extensions=.~.extpool,extpool__other
  changed=.changed+.((l{extcodes){extensions i.extpool)~:(r{extcodes__other){extensions i.extpool__other
  unknown=.(-.l{sizeknown)+.(-.r{sizeknown__other)+.(-.l{timeknown)+.(-.r{timeknown__other)+.(-.l{extknown)+.-.r{extknown__other
  labels=.(<'unknown_metadata') (both#~unknown)}labels
  changed=.changed*.-.unknown
 end.
 labels=.(<'metadata_changed') (both#~changed)}labels
end.
if. kind-:'active' do.
 present=.I.ri<n__other
 states=.(present{ri){statecodes__other
 decoded=.states{statepool__other
 labels=.(<'unknown') (present#~decoded=<'unknown')}labels
 labels=.(<'missing_recorded') (present#~decoded=<'missing')}labels
end.
guard''
(<keys),(<li),(<ri),<labels
)

NB. Filename+known-size candidate GROUPS, never content-verified pairs.
NB. y: other dataset; maximum groups returned. Group row lists retain all members.
potentialmatches=:3 :0
guard''
'other limit'=.y
assert. limit>:0
shared=.~.namepool,namepool__other
left=.I.sizeknown
right=.I.sizeknown__other
if. kind-:'active' do.
 left=.left#~(left{statecodes)e.statepool i.'new';'changed';'unchanged'
end.
if. kind__other-:'active' do.
 right=.right#~(right{statecodes__other)e.statepool__other i.'new';'changed';'unchanged'
end.
lk=.((left{namecodes){shared i.namepool),.left{sizes
rk=.((right{namecodes__other){shared i.namepool__other),.right{sizes__other
lu=.~.lk
ru=.~.rk
lg=.lk </.left
rg=.rk </.right
mapping=.lu i.ru
match=.(limit<.#I.mapping<#lu){.I.mapping<#lu
keys=.match{ru
guard''
(<((0{"1 keys){shared)),(<1{"1 keys),(<(match{mapping){lg),(<match{rg),<'metadata_candidates_not_content_verified'
)
cocurrent 'base'
