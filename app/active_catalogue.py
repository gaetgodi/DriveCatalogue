"""Read-only active-inventory queries. No scanner, Tk or hardware dependencies."""
from contextlib import contextmanager
from dataclasses import dataclass, replace
import json
from pathlib import Path
import sqlite3
import time

PAGE_SIZE=200
SYSTEM_PREFIXES=('windows/','program files/','program files (x86)/','programdata/',
                 '$recycle.bin/','system volume information/')


def escaped(value):
    return value.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')


def folder(value):
    value=value.replace('\\','/').strip('/')
    if any(p in ('.','..') for p in value.split('/')):
        raise ValueError('Use a relative folder without parent components')
    return value


@dataclass(frozen=True)
class ActiveSearch:
    scope_id: str
    scan_id: str | None=None
    text: str=''
    extension: str=''
    state: str=''
    directory: str=''
    recursive: bool=True
    hide_system: bool=False
    exact_name: str=''


class QueryCancelled(Exception):
    pass


class ActiveCatalogue:
    def __init__(self, filename):
        self.path=Path(filename).resolve(strict=True)
        # Validate without opening arbitrary archive WAL/SHM through this adapter.
        with self.path.open('rb') as stream: header=stream.read(100)
        if header[:16]!=b'SQLite format 3\0' or int.from_bytes(header[68:72],'big')!=1145263666:
            raise ValueError('Select a separate active inventory database; use Historical archive for legacy catalogues')
        with self.connection() as db:
            if db.execute('SELECT DISTINCT schema_version FROM inventory').fetchall()!=[(2,)]:
                raise ValueError('Unsupported active inventory schema')

    @contextmanager
    def connection(self, cancel=None, seconds=60):
        db=sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=2)
        deadline=time.monotonic()+seconds
        def stopped(): return time.monotonic()>deadline or bool(cancel and cancel.is_set())
        try:
            db.execute('PRAGMA query_only=ON'); db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA temp_store=MEMORY')
            db.set_progress_handler(stopped,1000)
            if stopped(): raise QueryCancelled('Query cancelled')
            yield db
        except sqlite3.OperationalError as exc:
            if stopped(): raise QueryCancelled('Query cancelled or timed out') from exc
            raise
        finally: db.close()

    def query(self, sql, args=(), cancel=None):
        with self.connection(cancel) as db:
            db.row_factory=sqlite3.Row
            return [dict(r) for r in db.execute(sql,args)]

    def registrations(self, cancel=None):
        return {table:self.query('SELECT * FROM '+table, cancel=cancel) for table in
                ('computer','volume','drive','mount','volume_extent','scan_scope','entity_revision')}

    def scans(self, scope_id, cancel=None):
        return self.query('SELECT * FROM scan WHERE scope_id=? ORDER BY rowid DESC',(scope_id,),cancel)

    def relation(self, spec):
        if not spec.scope_id: raise ValueError('Select an inventory scope')
        args=[spec.scope_id]
        if spec.scan_id:
            source='observation o JOIN scan s ON s.scan_id=o.scan_id'
            where='s.scope_id=? AND o.scan_id=?'; args.append(spec.scan_id)
        else:
            source=('current_file c JOIN observation o ON o.scan_id=c.scan_id AND o.path_id=c.path_id '
                    'JOIN scan s ON s.scan_id=o.scan_id')
            where='c.scope_id=?'
        # Names/extensions are derived from recorded paths, never source files.
        sql=('SELECT o.path_id,o.file_id,o.version_id,o.spelling AS path,o.state,o.observed_at,'
             'o.scan_id,s.status AS scan_status,s.started_at,s.ended_at,v.size,v.mtime_ns,'
             "v.birth_ns,v.attributes,v.mode,pc.name AS computer,m.path AS mount_path,s.inventory_id,"
             "CASE WHEN sc.relative_root='' THEN o.spelling ELSE sc.relative_root||'/'||o.spelling END AS volume_path FROM "+source+
             ' JOIN mount m ON m.mount_id=s.mount_id JOIN computer pc ON pc.computer_id=m.computer_id'
             ' JOIN scan_scope sc ON sc.scope_id=s.scope_id'
             ' JOIN file_version v ON v.version_id=o.version_id WHERE '+where)
        return sql,args

    def filtered(self, spec):
        sql,args=self.relation(spec)
        clauses=[]
        if spec.text:
            clauses.append("instr(lower(path),lower(?))>0"); args.append(spec.text)
        if spec.extension:
            ext=spec.extension if spec.extension.startswith('.') else '.'+spec.extension
            clauses.append('lower(substr(path,-?))=lower(?)'); args.extend((len(ext),ext))
        if spec.state:
            if spec.state=='current': clauses.append("state IN ('new','changed','unchanged')")
            elif spec.state in ('new','changed','unchanged','missing','unknown'):
                clauses.append('state=?'); args.append(spec.state)
            else: raise ValueError('Unsupported state filter')
        prefix=folder(spec.directory)
        if prefix:
            clauses.append("path LIKE ? ESCAPE char(92)"); args.append(escaped(prefix+'/')+'%')
        if not spec.recursive:
            clauses.append("instr(substr(path,?),'/')=0"); args.append(len(prefix)+2 if prefix else 1)
        if spec.hide_system:
            for system in SYSTEM_PREFIXES:
                clauses.append('lower(volume_path) NOT LIKE ?'); args.append(system+'%')
        if spec.exact_name:
            clauses.append('filename=? COLLATE BINARY'); args.append(spec.exact_name)
        # Filename extraction via a registered deterministic Python function avoids
        # relying on optional SQLite reverse() extensions.
        sql='SELECT *,catalogue_name(path) AS filename FROM ('+sql+')'
        return 'SELECT * FROM ('+sql+')'+(' WHERE '+' AND '.join(clauses) if clauses else ''),args

    @contextmanager
    def file_connection(self,cancel=None):
        with self.connection(cancel) as db:
            db.row_factory=sqlite3.Row
            db.create_function('catalogue_name',1,lambda p:p.rsplit('/',1)[-1],deterministic=True)
            yield db

    def files(self, spec, page=0, cancel=None):
        if page<0: raise ValueError('Invalid page')
        sql,args=self.filtered(spec)
        with self.file_connection(cancel) as db:
            return [dict(r) for r in db.execute(sql+' ORDER BY path COLLATE BINARY,path_id LIMIT ? OFFSET ?',
                                               (*args,PAGE_SIZE+1,page*PAGE_SIZE))]

    def totals(self,spec,cancel=None):
        sql,args=self.filtered(spec)
        with self.file_connection(cancel) as db:
            return dict(db.execute('SELECT count(*) AS records,coalesce(sum(size),0) AS bytes FROM ('+sql+')',args).fetchone())

    def folder_totals(self,spec,cancel=None):
        base=replace(spec,text='',extension='',state='',recursive=True,hide_system=False,exact_name='')
        with self.file_connection(cancel) as db:
            db.execute('BEGIN')
            def aggregate(selected):
                sql,args=self.filtered(selected)
                return dict(db.execute('SELECT count(*) AS records,coalesce(sum(size),0) AS bytes FROM ('+sql+')',args).fetchone())
            direct=aggregate(replace(base,recursive=False))
            combined=aggregate(base)
        return tuple((r['records'],r['bytes']) for r in
                     (direct,{k:combined[k]-direct[k] for k in direct},combined))

    def directories(self,spec,page=0,cancel=None):
        # Navigation depends on scope/snapshot and hide-system only, not search text.
        nav=replace(spec,text='',extension='',state='',directory='',recursive=True,exact_name='')
        sql,args=self.filtered(nav)
        prefix=folder(spec.directory)
        offset=len(prefix)+2 if prefix else 1
        suffix="substr(path,?)"
        query=('SELECT substr(tail,1,instr(tail,\'/\')-1) AS name,count(*) AS records,sum(size) AS bytes '
               'FROM (SELECT '+suffix+' AS tail,size FROM ('+sql+') WHERE path LIKE ? ESCAPE char(92)) '
               "WHERE instr(tail,'/')>0 GROUP BY name COLLATE BINARY")
        with self.file_connection(cancel) as db:
            if spec.scan_id:
                selected=db.execute('SELECT scan_id FROM scan WHERE scope_id=? AND scan_id=?',(spec.scope_id,spec.scan_id)).fetchone()
            else:
                selected=db.execute("SELECT scan_id FROM scan WHERE scope_id=? AND inventory_id=(SELECT inventory_id FROM local_owner) "
                                    "AND status IN ('completed','partial') ORDER BY rowid DESC LIMIT 1",(spec.scope_id,)).fetchone()
            def child(path,root):
                if root and not path.startswith(root+'/'): return None
                rest=path[len(root)+1:] if root else path
                return rest.split('/',1)[0] or None
            db.create_function('catalogue_child',2,child,deterministic=True)
            coverage='SELECT catalogue_child(relative_path,?) AS name,0 AS records,0 AS bytes FROM scan_coverage WHERE scan_id=? AND outcome=\'complete\''
            coverage_args=[prefix,selected[0] if selected else None]
            if spec.hide_system:
                scope_root=db.execute('SELECT relative_root FROM scan_scope WHERE scope_id=?',(spec.scope_id,)).fetchone()
                root_prefix=(scope_root[0]+'/' if scope_root and scope_root[0] else '')
                for system in SYSTEM_PREFIXES:
                    coverage+=" AND lower(?||relative_path||'/') NOT LIKE ?"; coverage_args.extend((root_prefix,system+'%'))
            combined=('SELECT name,sum(records) AS records,sum(bytes) AS bytes FROM ('+query+' UNION ALL '+coverage+
                      ') WHERE name IS NOT NULL GROUP BY name COLLATE BINARY ORDER BY name COLLATE BINARY LIMIT ? OFFSET ?')
            return [dict(r) for r in db.execute(combined,(offset,*args,escaped(prefix+'/')+'%' if prefix else '%',
                                                         *coverage_args,PAGE_SIZE+1,page*PAGE_SIZE))]

    def history(self,scope_id,path_id,page=0,cancel=None):
        return self.query('SELECT o.*,s.started_at,s.ended_at,s.status,v.size,v.mtime_ns '
            'FROM observation o JOIN scan s USING(scan_id) JOIN file_version v USING(version_id) '
            'WHERE s.scope_id=? AND o.path_id=? ORDER BY s.rowid DESC LIMIT ? OFFSET ?',
            (scope_id,path_id,PAGE_SIZE+1,page*PAGE_SIZE),cancel)

    def duplicates(self,spec,page=0,cancel=None):
        sql,args=self.filtered(replace(spec,exact_name=''))
        with self.file_connection(cancel) as db:
            return [dict(r) for r in db.execute('SELECT filename,count(*) AS records,sum(size) AS bytes '
                'FROM ('+sql+") WHERE state IN ('new','changed','unchanged') GROUP BY filename COLLATE BINARY "
                'HAVING count(*)>1 ORDER BY records DESC,filename COLLATE BINARY LIMIT ? OFFSET ?',
                (*args,PAGE_SIZE+1,page*PAGE_SIZE))]

    def compare(self,scope_id,before,after,page=0,cancel=None,hide_system=False):
        # Explicit IDs prevent comparing scopes by coincidence. Uncertainty is
        # displayed as uncertainty, never inferred as a deletion/rename.
        with self.connection(cancel) as db:
            scans=db.execute('SELECT scan_id FROM scan WHERE scope_id=? AND scan_id IN (?,?)',(scope_id,before,after)).fetchall()
            if before==after or len(scans)!=2: raise ValueError('Choose two distinct scans in the same scope')
        old,args1=self.relation(ActiveSearch(scope_id,before))
        new,args2=self.relation(ActiveSearch(scope_id,after))
        sql=('WITH old AS ('+old+'),new AS ('+new+'),ids AS (SELECT path_id FROM old UNION SELECT path_id FROM new) '
             'SELECT ids.path_id,coalesce(n.path,o.path) AS path,coalesce(n.volume_path,o.volume_path) AS volume_path,o.state AS before_state,n.state AS after_state,'
             'o.size AS before_size,n.size AS after_size,CASE '
             "WHEN n.scan_id IS NULL THEN 'unobserved' WHEN n.state='unknown' THEN 'unknown' "
             "WHEN n.state='missing' THEN 'missing' WHEN o.scan_id IS NULL OR o.state='missing' THEN 'added' "
             "WHEN n.version_id!=o.version_id OR n.file_id!=o.file_id THEN 'changed' "
             "WHEN n.path!=o.path THEN 'spelling changed' ELSE 'unchanged' END AS comparison "
             'FROM ids LEFT JOIN old o USING(path_id) LEFT JOIN new n USING(path_id)')
        clauses=[]; args=[*args1,*args2]
        if hide_system:
            for system in SYSTEM_PREFIXES:
                clauses.append('lower(volume_path) NOT LIKE ?'); args.append(system+'%')
        if clauses: sql='SELECT * FROM ('+sql+') WHERE '+' AND '.join(clauses)
        return self.query(sql+' ORDER BY path COLLATE BINARY,path_id LIMIT ? OFFSET ?',(*args,PAGE_SIZE+1,page*PAGE_SIZE),cancel)

    def scan_details(self,scan_id,page=0,cancel=None):
        return self.query('SELECT relative_path,operation,code,message,coverage_impact FROM scan_error '
                          'WHERE scan_id=? ORDER BY relative_path LIMIT ? OFFSET ?',
                          (scan_id,PAGE_SIZE+1,page*PAGE_SIZE),cancel)

    def coverage_summary(self,spec,cancel=None):
        sql='SELECT scan_id,status FROM scan WHERE scope_id=?'
        args=[spec.scope_id]
        if spec.scan_id:
            sql+=' AND scan_id=?'; args.append(spec.scan_id)
        else:
            sql+=" AND inventory_id=(SELECT inventory_id FROM local_owner) AND status IN ('completed','partial')"
        with self.connection(cancel) as db:
            row=db.execute(sql+' ORDER BY rowid DESC LIMIT 1',args).fetchone()
            if not row: return None
            errors=db.execute('SELECT count(*) FROM scan_error WHERE scan_id=?',(row[0],)).fetchone()[0]
            coverage=dict(db.execute('SELECT outcome,count(*) FROM scan_coverage WHERE scan_id=? GROUP BY outcome',(row[0],)))
            return {'scan_id':row[0],'status':row[1],'errors':errors,'coverage':coverage}
