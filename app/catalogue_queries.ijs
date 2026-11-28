NB. Independent J 9.8.8 prototype. SQLite remains authoritative; no JHS.
NB. Requires the installed data/sqlite addon and its native library.
3 : 0 ''
addon=. 2!:5 'J_SQLITE_ADDON'
NB. An unset variable can return boolean 0; only load a nonempty literal path.
if. (2 = 3!:0 addon) *. 0 < #addon do. load addon else. require 'data/sqlite' end.
)
coclass 'drivecatalogue'

sqlquote=: 3 : 0
'''' , (y rplc '''';'''''') , ''''
)
basename=: 3 : '> {: <;._1 ''/'',y'
extension=: 3 : 0
n=. basename y
p=. n i: '.'
if. p<#n do. p}.n else. '' end.
)

NB. Input: database path; scope UUID; scan UUID (empty means published current).
loadactive=: 3 : 0
'file scope scan'=. y
NB. A fresh object avoids reusing another session's cached writable connection.
db=. (file;'readonly nowal') conew 'psqlite'
try.
  sqlcmd__db 'PRAGMA query_only=ON'
  sqlcmd__db 'BEGIN'
  assert. 1145263666 = {. sqlexec__db 'PRAGMA application_id'
  assert. 2 = {. sqlexec__db 'SELECT DISTINCT schema_version FROM inventory'
  assert. 1 = {. sqlexec__db 'SELECT count(*) FROM scan_scope WHERE scope_id=',sqlquote scope
  if. #scan do.
    assert. 1 = {. sqlexec__db 'SELECT count(*) FROM scan WHERE scope_id=',(sqlquote scope),' AND scan_id=',sqlquote scan
    source=. 'observation o JOIN scan s ON s.scan_id=o.scan_id'
    whr=. 's.scope_id=',(sqlquote scope),' AND o.scan_id=',sqlquote scan
  else.
    source=. 'current_file c JOIN observation o ON o.scan_id=c.scan_id AND o.path_id=c.path_id JOIN scan s ON s.scan_id=o.scan_id'
    whr=. 'c.scope_id=',sqlquote scope
  end.
  query=: 'SELECT o.spelling AS path,v.size,o.state FROM ',source,' JOIN file_version v ON v.version_id=o.version_id WHERE ',whr,' ORDER BY path COLLATE BINARY,o.path_id'
  start=. 6!:1''
  'headers columns'=. sqlread__db query
  paths=: 0{::columns
  sizes=: 1{::columns
  states=: 2{::columns
  namepool=: ~.basename each paths
  names=: namepool i. basename each paths
  extensionpool=: ~.extension each paths
  extensions=: extensionpool i. extension each paths
  pathpool=: ~.paths
  pathcodes=: pathpool i. paths
  loadseconds=: (6!:1'')-start
  NB. Reference queries use the SAME read transaction/snapshot and binary names.
  sqlcount=: {.sqlexec__db 'SELECT count(*) FROM (',query,')'
  sqlbytes=: {.sqlexec__db 'SELECT coalesce(sum(size),0) FROM (',query,')'
  filenamequery=. 'WITH RECURSIVE parts(path,size,state,tail) AS (SELECT path,size,state,path FROM (',query,') UNION ALL SELECT path,size,state,substr(tail,instr(tail,''/'')+1) FROM parts WHERE instr(tail,''/'')>0) SELECT path,size,state,tail AS filename FROM parts WHERE instr(tail,''/'')=0'
  nameprobe=: ''
  extensionprobe=: ''
  pathprobe=: ''
  if. #paths do.
    nameprobe=: basename >{.paths
    extensionprobe=: extension >{.paths
    pathprobe=: >{.paths
  end.
  sizeprobe=: 100
  start=. 6!:1''
  sqlnamecount=: {.sqlexec__db 'SELECT count(*) FROM (',filenamequery,') WHERE filename=',sqlquote nameprobe
  if. #extensionprobe do.
    sqlextcount=: {.sqlexec__db 'SELECT count(*) FROM (',filenamequery,') WHERE substr(filename,-',(":#extensionprobe),')=',sqlquote extensionprobe
  else.
    sqlextcount=: {.sqlexec__db 'SELECT count(*) FROM (',filenamequery,') WHERE instr(filename,''.'')=0'
  end.
  sqlpathcount=: {.sqlexec__db 'SELECT count(*) FROM (',query,') WHERE instr(path,', (sqlquote pathprobe),')>0'
  sqlsizecount=: {.sqlexec__db 'SELECT count(*) FROM (',query,') WHERE size>=',":sizeprobe
  'duplicateheaders duplicatedata'=. sqlread__db 'SELECT filename,count(*) AS n FROM (',filenamequery,') WHERE state IN (''new'',''changed'',''unchanged'') GROUP BY filename COLLATE BINARY HAVING count(*)>1 ORDER BY filename COLLATE BINARY'
  sqlduplicatenames=: 0{::duplicatedata
  sqlduplicatecounts=: 1{::duplicatedata
  sqlqueryseconds=: (6!:1'')-start
  sqlcmd__db 'COMMIT'
catch.
  sqlclose__db ''
  throw.
end.
sqlclose__db ''
(#paths);(+/sizes);loadseconds
)

NB. Return row indices; combine them with e./intersection or apply to columns.
nameis=: 3 : 'I. names = namepool i. <y'
extensionis=: 3 : 'I. extensions = extensionpool i. <y'
pathis=: 3 : 'I. pathcodes = pathpool i. <y'
pathcontains=: 3 : 'I. +./ &> (<y) E.&.> paths'
sizeatleast=: 3 : 'I. sizes >: y'
rows=: 3 : '(y{paths);(y{sizes);y{states'

NB. Group exact, case-sensitive names of present files, not missing/unknown.
duplicatenames=: 3 : 0
present=. states e. 'new';'changed';'unchanged'
n=. present#names
keys=. ~.n
counts=. #/.~ n
(namepool{~(counts>1)#keys);(counts>1)#counts
)
extensiongroups=: 3 : '(extensionpool{~~.extensions);#/.~ extensions'

NB. Equivalence check without opening another snapshot. No filesystem writes.
verify=: 3 : 0
assert. sqlcount=#paths
assert. sqlbytes=+/sizes
assert. sqlnamecount=#nameis nameprobe
assert. sqlextcount=#extensionis extensionprobe
assert. sqlpathcount=#pathcontains pathprobe
assert. sqlsizecount=#sizeatleast sizeprobe
'dn dc'=. duplicatenames''
order=. /: dn
assert. sqlduplicatenames -: order{dn
assert. sqlduplicatecounts -: order{dc
1
)
cocurrent 'base'
