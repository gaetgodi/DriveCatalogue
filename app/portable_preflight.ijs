NB. Read-only dependency check. The only SQLite database is in memory.
check=:3 :0
try.
 assert. IFWIN*.IF64
 require 'task convert/json data/sqlite'
 db=.(':memory:';'create') conew 'psqlite'
 version=.sqlexec__db 'SELECT sqlite_version()'
 sqlclose__db''
 text=.'J: ',(9!:14''),LF,'SQLite addon loaded; in-memory query passed.',LF
 session=.a.{~0".2!:5 'DRIVE_CATALOGUE_BOOT_SESSION_BYTES'
 name=.'dependency-ok.txt'
 if. IFQT do.
  assert. 'jqt'-:wd 'qwd'
  name=.'qt-dependency-ok.txt'
 end.
 text fwrite session,'/',name
 exit 0
catch.
 session=.a.{~0".2!:5 'DRIVE_CATALOGUE_BOOT_SESSION_BYTES'
 (13!:12'') fwrite session,'/dependency-error.txt'
 exit 1
end.
)
check''
