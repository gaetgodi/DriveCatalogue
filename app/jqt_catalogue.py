"""Launch the JQt catalogue; Python only supervises processes and acquires inventories.

No catalogue calculations live here. The J model/engine own all displayed selections.
"""
import argparse
import ctypes
from ctypes import wintypes
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
sys.dont_write_bytecode = True
import catalogue_scan_control as scan_ui

ROOT = Path(__file__).resolve().parent
J_BIN = Path(r'C:\Program Files\J9.8\bin')


def atomic_json(path, value):
    tmp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        tmp.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        for attempt in range(5):
            try:
                os.replace(tmp,path)
                break
            except PermissionError:
                if attempt==4: raise
                time.sleep(.01)
    finally:
        tmp.unlink(missing_ok=True)


def readonly(path):
    db = sqlite3.connect(Path(path).resolve(strict=True).as_uri() + '?mode=ro', uri=True)
    db.execute('PRAGMA query_only=ON')
    return db


def decode_scan_request(text):
    request=json.loads(text)
    # Installed J JSON encodes UTF-8 string bytes as \u00XX. Decode only packets
    # explicitly tagged by this GUI; ordinary Python/JSON callers remain unchanged.
    if request.pop('_encoding',None)=='j-utf8-bytes':
        request={key:value.encode('latin1').decode('utf-8') if isinstance(value,str) else value
                 for key,value in request.items()}
    return request


def volume_identity(target):
    """Ordinary volume identification only: no storage/device/hardware IOCTLs."""
    if os.name != 'nt':
        raise ValueError('Windows drive selection is required')
    if len(target) != 3 or target[1:] != ':\\' or not target[0].isalpha():
        raise ValueError('Enter an exact drive root such as X:\\')
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    k.GetDriveTypeW.restype = wintypes.UINT
    k.GetVolumeNameForVolumeMountPointW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    k.GetVolumeNameForVolumeMountPointW.restype = wintypes.BOOL
    k.GetVolumeInformationW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
        wintypes.LPWSTR, wintypes.DWORD]
    k.GetVolumeInformationW.restype = wintypes.BOOL
    drive_type = k.GetDriveTypeW(target)
    if drive_type not in (2, 3, 5):
        raise ValueError('Target must be an available local fixed, removable or optical drive')
    guid = ctypes.create_unicode_buffer(1024)
    label = ctypes.create_unicode_buffer(261)
    filesystem = ctypes.create_unicode_buffer(261)
    serial, maximum, flags = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
    if not k.GetVolumeNameForVolumeMountPointW(target, guid, len(guid)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not k.GetVolumeInformationW(target, label, len(label), ctypes.byref(serial),
            ctypes.byref(maximum), ctypes.byref(flags), filesystem, len(filesystem)):
        raise ctypes.WinError(ctypes.get_last_error())
    k.GetDiskFreeSpaceExW.argtypes=[wintypes.LPCWSTR,ctypes.POINTER(ctypes.c_ulonglong),ctypes.POINTER(ctypes.c_ulonglong),ctypes.POINTER(ctypes.c_ulonglong)]
    k.GetDiskFreeSpaceExW.restype=wintypes.BOOL
    available,total,free=ctypes.c_ulonglong(),ctypes.c_ulonglong(),ctypes.c_ulonglong()
    capacity=total.value if k.GetDiskFreeSpaceExW(target,ctypes.byref(available),ctypes.byref(total),ctypes.byref(free)) else None
    result=dict(volume_guid=guid.value, serial=serial.value, filesystem=filesystem.value,
                drive_type=drive_type, label=label.value,capacity=capacity,
                identity_reliable=True,case_sensitive=False)
    if drive_type==5:
        result.update(optical_media_identity(target))
        # CDFS/UDF identifiers and labels can be blank or duplicated, and the
        # mount GUID identifies the device.  The manifest detects ordinary
        # swaps but is evidence, not a globally unique disc identifier.
        result['identity_reliable']=False
        result['case_sensitive']=True
    return result


def optical_media_identity(target):
    """Fingerprint the optical root metadata without opening file content.

    Exact spelling is hashed.  This deliberately bounded check is quick enough
    for drive refresh and pre-start revalidation.  It detects ordinary media
    swaps but is not claimed as globally unique; optical refresh always needs
    explicit owner confirmation.  Failures are hashed and counted.
    """
    from active_inventory import extended_path, reparse
    digest=hashlib.sha256()
    entries=errors=0
    directory=Path(target)
    try:
        with os.scandir(extended_path(directory)) as stream:
            children=sorted(stream,key=lambda entry:entry.name)
    except OSError as exc:
        errors+=1
        digest.update(json.dumps(['error','',getattr(exc,'winerror',None),getattr(exc,'errno',None)],
                                  separators=(',',':')).encode('utf-8','surrogatepass'))
        children=[]
    for entry in children:
        try:
            st=os.stat(extended_path(directory/entry.name),follow_symlinks=False)
            is_directory=stat.S_ISDIR(st.st_mode) and not reparse(st)
            record=['d' if is_directory else 'f',entry.name,st.st_size,st.st_mtime_ns,
                    getattr(st,'st_file_attributes',None),st.st_mode]
            digest.update(json.dumps(record,ensure_ascii=False,separators=(',',':')).encode('utf-8','surrogatepass'))
            entries+=1
        except OSError as exc:
            errors+=1
            digest.update(json.dumps(['error',entry.name,getattr(exc,'winerror',None),getattr(exc,'errno',None)],
                                      ensure_ascii=False,separators=(',',':')).encode('utf-8','surrogatepass'))
    return dict(media_fingerprint='sha256:'+digest.hexdigest(),media_entry_count=entries,
                media_identity_errors=errors)


def checked_path(path):
    p = Path(path).absolute()
    for part in (p, *p.parents):
        if part.exists() and (part.is_symlink() or part.is_junction()):
            raise ValueError('Database and scope paths must not traverse links or junctions')
    return p.resolve()


def validate_destination(database, target=''):
    if not str(database).strip():
        raise ValueError('Choose or create a catalogue (.sqlite)…')
    drive=PureWindowsPath(database).drive
    if drive.startswith('\\\\') and not (drive.startswith('\\\\?\\') and len(drive)==6 and drive[-1]==':'):
        raise ValueError('Choose a local catalogue folder inside this Windows system. Network and VirtualBox shared folders do not support the required SQLite WAL workflow.')
    path=checked_path(database)
    if path.suffix.lower()!='.sqlite':
        raise ValueError('Choose a new catalogue filename ending in .sqlite')
    if scan_ui.destination_exists(path):
        raise ValueError('New baseline requires a brand-new database. This name already exists (or has SQLite sidecars). Choose a new name, or use Refresh for the existing catalogue; its history will not be overwritten.')
    if path.is_relative_to(ROOT):
        raise ValueError('Choose a database outside the software repository')
    if target and scan_ui.path_within(path,checked_path(target)):
        raise ValueError('Catalogue database must be outside the scanned directory tree')
    if not path.parent.is_dir():
        raise ValueError('Database parent folder must already exist')
    scan_ui.writable_directory(path.parent)
    return str(path)


def prepare_scan(request, registry=None):
    """Read-only plan. Never register or scan while preparing/previewing."""
    mode=request['mode']
    if mode not in ('new','refresh'): raise ValueError('Choose New Scan or Refresh')
    if not request.get('database','').strip():
        raise ValueError('A separate active database is required')
    database = checked_path(request['database'])
    # Reject the F:-database-for-new-G: defect before any source/volume access.
    if mode=='new' and scan_ui.destination_exists(database):
        raise ValueError('New baseline requires a brand-new database. This name already exists (or has SQLite sidecars). Choose a new name, or use Refresh for the existing catalogue; its history will not be overwritten.')
    spelling=request['target'].strip().replace('/','\\')
    parsed=PureWindowsPath(spelling)
    if not parsed.is_absolute() or len(parsed.drive)!=2 or '..' in parsed.parts:
        raise ValueError('Choose a connected drive or an absolute local path in Advanced')
    drive_root=parsed.drive.upper()+'\\'
    identity = volume_identity(drive_root)
    target = str(parsed)
    root = checked_path(target)
    if not root.is_dir(): raise ValueError('Drive or selected folder unavailable')
    if not database.parent.is_dir():
        raise ValueError('Database parent folder must already exist')
    # New databases stay outside the repository; existing catalogues keep their location.
    if mode=='new' and database.is_relative_to(ROOT):
        raise ValueError('Choose a database outside the software repository')
    runtime=request.get('runtime','')
    scope = request.get('scope', '')
    mount = ''
    registered_computer = ''
    registration=None
    relative_root=root.relative_to(checked_path(drive_root)).as_posix() if root!=checked_path(drive_root) else ''
    new_mount=False
    mount_path=drive_root
    if mode == 'refresh':
        if registry is None: raise ValueError('Choose a remembered catalogue and resolve its identity explicitly')
        registration=registry.select(request.get('catalogue_id',''))
        if registration.get('identity_conflicts'):
            raise ValueError('Conflicting recorded identity evidence; resolve the registration before refreshing')
        if Path(registration['database'])!=database:
            raise ValueError('Destination does not belong to the selected catalogue')
        scope=registration['scope_id']
        if str(request.get('identity_asserted',''))!='1':
            raise ValueError('Confirm that this registered computer, physical drive and volume match the selected drive')
        guid=registration.get('volume_guid') or registration.get('owner_volume_guid')
        serial=registration.get('serial') or registration.get('owner_serial')
        recorded_fingerprint=(registration.get('media_fingerprint') or
                              registration.get('owner_media_fingerprint'))
        if identity['drive_type']!=5 and guid and scan_ui.guid_key(guid)!=scan_ui.guid_key(identity['volume_guid']):
            raise ValueError('Recorded volume identity contradicts the selected drive; resolve the registration separately')
        if serial and str(serial)!='0' and identity['serial'] and str(serial)!=str(identity['serial']):
            raise ValueError('Recorded volume serial contradicts the selected drive')
        if identity['drive_type']==5:
            if not recorded_fingerprint:
                # Older registrations have no media manifest.  The existing
                # explicit assertion is the only safe reconciliation route.
                if str(request.get('identity_asserted',''))!='1':
                    raise ValueError('Optical media identity is unavailable; choose the catalogue explicitly and confirm the inserted disc')
            elif recorded_fingerprint!=identity.get('media_fingerprint'):
                raise ValueError('Inserted optical media does not match the selected catalogue; establish a new baseline catalogue for this disc')
        old_mount=PureWindowsPath(registration['old_mount'])
        if not old_mount.is_absolute() or len(old_mount.drive)!=2 or '..' in old_mount.parts:
            raise ValueError('Recorded mount requires explicit reconciliation before refreshing')
        # Older folder pilots registered a directory as their mount. Preserve that
        # directory as well as relative_root; selecting its drive must never widen scope.
        mount_suffix=Path(*old_mount.parts[1:])
        recorded_relative=PureWindowsPath(registration['relative_root'])
        if recorded_relative.drive or recorded_relative.is_absolute() or '..' in recorded_relative.parts:
            raise ValueError('Recorded scope requires explicit reconciliation before refreshing')
        expected_scope=(mount_suffix/registration['relative_root']).as_posix()
        if expected_scope=='.': expected_scope=''
        if relative_root and PureWindowsPath(relative_root)!=PureWindowsPath(expected_scope):
            raise ValueError('Manual target does not match the recorded scope; refresh cannot broaden its scope')
        relative_root=registration['relative_root']
        mount_path=str(Path(drive_root)/mount_suffix)
        root=checked_path(Path(mount_path)/relative_root)
        if not root.is_dir(): raise ValueError('Recorded scope is unavailable on the selected drive')
        target=str(root)
        from active_inventory import active_header
        active_header(database)  # Reject archive before SQLite sees any sidecar.
        with closing(readonly(database)) as db:
            row = db.execute('SELECT m.mount_id,m.path,sc.relative_root,p.name,s.inventory_id '
                'FROM scan s JOIN mount m USING(mount_id) JOIN scan_scope sc USING(scope_id) '
                'JOIN computer p USING(computer_id) WHERE s.scope_id=? '
                'AND s.inventory_id=(SELECT inventory_id FROM local_owner) ORDER BY s.rowid DESC LIMIT 1', (scope,)).fetchone()
            if not row:
                raise ValueError('Select an existing local active snapshot/scope to refresh')
            mount, old_root, relative_root, computer, source = row
            registered_computer = computer
            new_mount=PureWindowsPath(old_root)!=PureWindowsPath(mount_path)
            if new_mount and any(PureWindowsPath(path).drive.casefold()==old_mount.drive.casefold()
                                 for path in json.loads(registration['exclusions'])):
                raise ValueError('Recorded exclusions use the old drive letter; reconcile the scope explicitly before refreshing')
            if db.execute("SELECT 1 FROM scan WHERE status='running'").fetchone():
                raise ValueError('A running/interrupted scan exists; use documented explicit recovery first')
    # Refresh may resolve a recorded folder scope below the selected drive root.
    # Compare against that final scope, never against the whole volume.
    if scan_ui.path_within(database,root):
        raise ValueError('Catalogue database must be outside the scanned directory tree')
    if runtime and scan_ui.path_within(checked_path(runtime),root):
        raise ValueError('Runtime outputs overlap the selected scope; restart with an external runtime directory')
    if mode=='new':
        validate_destination(database,root)
    return dict(mode=mode, target=target, database=str(database), identity=identity,
                scope=scope, mount=mount, nonce=str(uuid.uuid4()), expires=time.time()+300,
                confirmation='SCAN '+target+' -> '+str(database), computer=socket.gethostname(),runtime=runtime,
                registered_computer=registered_computer,registration=registration,new_mount=new_mount,
                drive_root=drive_root,mount_path=mount_path,relative_root=relative_root,inputs=scan_ui.bound_inputs(request),
                catalogue_id=request.get('catalogue_id',''),identity_asserted=request.get('identity_asserted',''))


def execute_scan(plan, confirmation, session, registry=None):
    """Only this explicit confirmation path imports the acquisition component."""
    if confirmation != plan['confirmation'] or time.time() > plan['expires']:
        raise ValueError('Scan confirmation missing or expired; prepare a new plan')
    if (session/'scan-cancel').exists():
        raise ValueError('Scan cancelled before start')
    # Revalidate the target immediately before any DB creation/registration/write.
    current = prepare_scan(plan,registry) if registry is not None else prepare_scan(plan)
    if scan_ui.identity_key(current['identity']) != scan_ui.identity_key(plan['identity']) or current['mount'] != plan['mount']:
        raise ValueError('Drive identity or registration changed since confirmation; scan refused')
    if current.get('registration')!=plan.get('registration'):
        raise ValueError('Registered catalogue changed; use Preview Scan again')
    from active_inventory import Inventory
    inv = None
    last_progress = 0
    def cancel():
        nonlocal last_progress
        stopped = (session/'scan-cancel').exists()
        if time.monotonic()-last_progress > 1:
            last_progress = time.monotonic()
            row = inv.db.execute('SELECT scan_id,status FROM scan ORDER BY rowid DESC LIMIT 1').fetchone()
            count = inv.db.execute('SELECT count(*) FROM observation WHERE scan_id=?',(row[0],)).fetchone()[0] if row else 0
            errors = inv.db.execute('SELECT count(*) FROM scan_error WHERE scan_id=?',(row[0],)).fetchone()[0] if row else 0
            progress=dict(status='cancelling' if stopped else 'running',records=count,errors=errors)
            try:
                (session/'scan-status.txt').write_text(scan_ui.format_status(progress),encoding='utf-8')
                atomic_json(session/'scan-status.json',progress)
            except OSError:
                pass  # A progress-file reader must not fail the underlying scan.
        return stopped
    try:
        if plan['mode'] == 'new':
            inv = Inventory.create(plan['database'])
            optical=plan['identity']['drive_type']==5
            evidence=[(('windows_optical_mount_guid' if optical else 'windows_volume_guid'),
                       plan['identity']['volume_guid'],'GetVolumeNameForVolumeMountPointW')]
            if plan['identity']['serial']:
                evidence.append(('windows_volume_serial',str(plan['identity']['serial']),'GetVolumeInformationW'))
            if optical and plan['identity'].get('media_fingerprint'):
                evidence.append(('optical_media_fingerprint',plan['identity']['media_fingerprint'],
                                 'read-only exact-spelling metadata manifest'))
            computer, volume, mount = inv.register(plan['computer'],plan.get('drive_root',plan['target']),
                case_sensitive=bool(plan['identity'].get('case_sensitive',False)),
                filesystem=plan['identity']['filesystem'],evidence=evidence)
            scope = inv.scope(volume,plan.get('relative_root',''),exclusions=[str(session)])
        else:
            inv = Inventory(plan['database']); mount=plan['mount']; scope=plan['scope']
            if plan.get('new_mount'):
                registration=plan['registration']
                _,_,mount=inv.register(registration['computer_name'],plan['mount_path'],
                    computer_id=registration['computer_id'],volume_id=registration['volume_id'],drive_ids=[])
        started=time.monotonic()
        scan=inv.scan(mount,scope,cancel=cancel)
        status,counts=inv.db.execute('SELECT status,counts FROM scan WHERE scan_id=?',(scan,)).fetchone()
        errors=inv.db.execute('SELECT count(*) FROM scan_error WHERE scan_id=?',(scan,)).fetchone()[0]
        messages=[dict(r) for r in inv.db.execute('SELECT relative_path,operation,code,message FROM scan_error WHERE scan_id=? LIMIT 100',(scan,))]
        return dict(status=status,scan=scan,scope=scope,counts=json.loads(counts),errors=errors,
                    error_details=messages,elapsed_seconds=round(time.monotonic()-started,2),database=plan['database'])
    finally:
        if inv: inv.close()


def service_scan(session, registry=None):
    """Private request queue; only a bound, single-use preview can launch a scanner."""
    registry=registry or scan_ui.CatalogueRegistry(session/'catalogues')
    thread=None; plan=None; drives=[]
    def publish_catalogues():
        atomic_json(session/'catalogue-list.json',dict(catalogues=registry.entries))
    def publish_status(value):
        # Human-readable text is the primary UI; JSON remains private IPC.
        (session/'scan-status.txt').write_text(scan_ui.format_status(value),encoding='utf-8')
        atomic_json(session/'scan-status.json',value)
    publish_catalogues()
    while not (session/'quit').exists():
        requests=sorted(session.glob('scan-request-*.ready'),key=lambda p:int(p.stem.rsplit('-',1)[1]))
        for ready in requests:
            if (session/'quit').exists(): break
            request_id=int(ready.stem.rsplit('-',1)[1])
            source=ready.with_suffix('.json')
            try:
                request=decode_scan_request(source.read_text(encoding='utf-8'))
            except OSError:
                continue
            ready.unlink();source.unlink()
            operation=request['operation']
            try:
                if operation=='remember':
                    registry.remember(request['database']);publish_catalogues()
                    continue
                if operation=='drives':
                    plan=None
                    drives=scan_ui.connected_drives(volume_identity)
                    atomic_json(session/'scan-ui.json',dict(request_id=request_id,operation=operation,drives=drives))
                    continue
                if operation=='choose-destination':
                    if thread and thread.is_alive():
                        raise ValueError('A scan is running; stop it safely before selecting a destination')
                    if request.get('mode')!='new':
                        raise ValueError('Refresh uses its fixed registered catalogue; choose New baseline for another filename')
                    from catalogue_windows_ui import choose_catalogue
                    suggested=''
                    try:
                        if request.get('target',''):
                            drive=PureWindowsPath(request['target']).drive.upper()+'\\'
                            suggested=scan_ui.suggest_catalogue_name(request['target'],(volume_identity(drive) or {}).get('label',''),
                                                                    request.get('initial_directory',''))
                    except Exception:
                        suggested=''
                    selected=choose_catalogue(request['picker_owner'],request.get('initial_directory',''),
                                              cancelled=lambda:(session/'quit').exists(),suggested=suggested)
                    if not selected:
                        atomic_json(session/'scan-ui.json',dict(request_id=request_id,operation=operation,picker_cancelled=1))
                        continue
                    plan=None
                    request['database']=selected
                    operation='destination'
                if operation in ('configure','destination'):
                    plan=None
                    target=request.get('target','')
                    if request['mode']=='new':
                        (session/'scan-identity.txt').write_text(scan_ui.identity_details(None,{}),encoding='utf-8')
                        database=request.get('database','').strip()
                        if database:
                            database=validate_destination(database,target)
                        chosen='';message='Choose or create a new .sqlite catalogue using Browse…, then Preview Scan.'
                        if request.get('baseline_source'):
                            message+='\nHistorical snapshots stay in '+request['baseline_source']+'\nThis establishes a separate refresh baseline; it does not convert or infer identity from historical records. Confirm the drive identity and exact scope in the preview.'
                    else:
                        evidence=volume_identity(PureWindowsPath(target).drive.upper()+'\\') if target else None
                        candidates=registry.candidates(evidence)
                        chosen=request.get('catalogue_id','')
                        if not chosen and len(candidates)==1: chosen=candidates[0]['id']
                        rows=[r for r in registry.entries if r['id']==chosen]
                        database=rows[0]['database'] if len(rows)==1 else ''
                        message=('Volume evidence matches one registration; confirm the recorded physical identity.' if len(candidates)==1 else
                                 'Identity is ambiguous or unrecorded. Choose the correct remembered catalogue and explicitly confirm its physical identity.')
                        if rows:
                            record=rows[0]
                            message+='\nCurrent computer: '+socket.gethostname()+'\n'+scan_ui.registration_summary(record)
                            recorded_guid=record.get('volume_guid') or record.get('owner_volume_guid')
                            if evidence and recorded_guid and record['id'] not in [c['id'] for c in candidates]:
                                message+=('\nWARNING: this catalogue was recorded for a different volume than the connected drive '
                                          +PureWindowsPath(target).drive.upper()+' (recorded mount '+str(record.get('old_mount','?'))+', volume '+str(recorded_guid)+'). '
                                          'Select the matching drive or catalogue; Preview Scan refuses a mismatched drive or volume.')
                            (session/'scan-identity.txt').write_text(scan_ui.identity_details(record,evidence),encoding='utf-8')
                    atomic_json(session/'scan-ui.json',dict(request_id=request_id,operation=operation,
                        database=database,catalogue_id=chosen,message=message,destination_valid=bool(database)))
                    continue
                if thread and thread.is_alive():
                    raise ValueError('A scan is already running; stop it safely before another preview')
                if operation=='prepare':
                    (session/'scan-cancel').unlink(missing_ok=True)
                    request['runtime']=str(session)
                    plan=prepare_scan(request,registry)
                    (session/'scan-identity.txt').write_text(scan_ui.identity_details(plan.get('registration'),plan.get('identity',{})),encoding='utf-8')
                    text=scan_ui.format_preview(plan)
                    (session/'scan-plan.txt').write_text(text,encoding='utf-8')
                    publish_status(dict(status='prepared',message=text,request_id=request_id,
                        nonce=plan['nonce'],inputs=plan['inputs'],confirmation=plan['confirmation'],
                        action_label='Start New Scan' if plan['mode']=='new' else 'Start Refresh'))
                elif operation=='start':
                    if not plan: raise ValueError('Use Preview Scan before starting')
                    scan_ui.validate_start(plan,request)
                    selected=plan;plan=None
                    publish_status(dict(status='starting',message='Confirmed target; checking the connected volume again.'))
                    def run(selected=selected,confirmation=request['confirmation']):
                        try:
                            result=execute_scan(selected,confirmation,session,registry)
                        except Exception as exc:
                            result=dict(status='failed',message=scan_ui.storage_error(exc,selected['database']),database=selected['database'],
                                        sqlite_errorcode=getattr(exc,'sqlite_errorcode',None),sqlite_errorname=getattr(exc,'sqlite_errorname',None))
                        if result['status'] in ('completed','partial','cancelled'):
                            try:
                                registry.remember(selected['database'],asserted_identity=selected['identity'],scope=result['scope'])
                                origin=selected['inputs'].get('baseline_source')
                                if origin and result['status']=='completed':
                                    with registry.lock:
                                        for entry in registry.entries:
                                            if entry['database']==str(selected['database']) and entry['scope_id']==result['scope']:
                                                entry['baseline_source']=origin
                                        scan_ui.write_json(registry.path,dict(version=1,catalogues=registry.entries))
                                publish_catalogues()
                                result['message']='Catalogue saved and available in Catalogues. Selecting it never starts another scan.'
                            except Exception as exc:
                                result['message']='Scan history saved, but the saved-catalogue list could not be updated: '+str(exc)
                        publish_status(result)
                        if result['status'] in ('completed','partial'):
                            try:      # separate process; the scan is already committed and published, so this can never affect it
                                import catalogue_indexer
                                catalogue_indexer.spawn(session,selected['database'])
                            except Exception:
                                pass
                    thread=threading.Thread(target=run);thread.start()
                else:
                    raise ValueError('Unknown scan operation')
            except Exception as exc:
                plan=None
                value=dict(status='failed',message=str(exc),request_id=request_id)
                if operation in ('drives','configure','destination','choose-destination'):
                    atomic_json(session/'scan-ui.json',dict(value,operation=operation,database=request.get('database','')))
                else:
                    publish_status(value)
        time.sleep(.15)
    (session/'scan-cancel').touch()
    if thread: thread.join()


def jq(value):
    return "'"+str(value).replace('\\','/').replace("'","''")+"'"


def launch(args):
    # All IPC/logs are private runtime output outside Git; never delete existing data.
    directory=checked_path(args.catalogue_directory)
    if directory.is_relative_to(ROOT): raise ValueError('Catalogue data must stay outside the software repository')
    registry=scan_ui.CatalogueRegistry(directory)
    runtime=args.runtime_directory
    if runtime:
        runtime=checked_path(runtime)
        if not runtime.is_dir() or runtime.is_relative_to(ROOT):
            raise ValueError('Runtime parent must exist outside the software repository')
    session=Path(tempfile.mkdtemp(prefix='drive-catalogue-jqt-',dir=runtime))
    (session/'catalogue-directory.txt').write_text(directory.as_posix(),encoding='utf-8')
    config=(f"SESSION_z_=:{jq(session)}\nAPPROOT_z_=:{jq(ROOT)}\n"
            f"ARCHIVE_UUID_z_=:{jq(uuid.uuid4())}\nPYTHON_z_=:{jq(sys.executable)}\n")
    for name,module in [('gui','catalogue_app.ijs'),('worker','catalogue_app_worker.ijs')]:
        (session/(name+'.ijs')).write_text(config+"'started' fwrite SESSION,'/"+name+"-started'\nboot=:3 :0\ntry.\nload "+jq(ROOT/module)+"\ncatch.\n(13!:12'') fwrite SESSION,'/"+name+"-boot-error.txt'\nend.\n)\nboot''\n",encoding='utf-8')
    if args.database or args.archive_database or args.active_database:
        selected=args.database or args.active_database or args.archive_database
        kind=args.kind if args.database else ('active' if args.active_database else 'archive')
        atomic_json(session/'startup.json',dict(kind=kind,database=str(selected.resolve()),
            archive=str(args.archive_database.resolve()) if args.archive_database else '',
            active=str(args.active_database.resolve()) if args.active_database else ''))
    if args.smoke: (session/'smoke').touch()
    workerlog=(session/'worker.log').open('wb')
    guilog=(session/'gui.log').open('wb')
    from catalogue_runtime_profile import isolated_command
    workercommand=isolated_command(args.j_bin,'jconsole.exe',session/'worker.ijs',session)
    guicommand=isolated_command(args.j_bin,'jqt.exe',session/'gui.ijs',session)
    worker=subprocess.Popen(workercommand,stdout=workerlog,stderr=subprocess.STDOUT,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    qt=subprocess.Popen(guicommand,stdout=guilog,stderr=subprocess.STDOUT)
    service=threading.Thread(target=service_scan,args=(session,registry));service.start()
    print('Private runtime session:',session,flush=True)
    try:
        deadline=time.monotonic()+(45 if args.smoke else 10**9)
        health_at=0
        while qt.poll() is None and not (session/'quit').exists():
            if time.monotonic()-health_at>=1:
                health_at=time.monotonic()
                code=worker.poll()
                try:
                    atomic_json(session/'worker-state.json',dict(status='running' if code is None else 'exited',exit_code=code if code is not None else 0))
                except OSError:
                    pass  # Optional heartbeat can retry after a brief reader/file-lock overlap.
            if (session/'gui-boot-error.txt').exists() or (session/'worker-boot-error.txt').exists():
                raise RuntimeError('Startup error; inspect private runtime logs')
            if time.monotonic()>deadline:
                raise TimeoutError('JQt smoke timed out; inspect private runtime logs')
            time.sleep(.2)
    finally:
        (session/'quit').touch(); (session/'cancel').touch(); (session/'scan-cancel').touch()
        service.join()
        try: worker.wait(timeout=15)
        except subprocess.TimeoutExpired: worker.terminate();worker.wait()
        # Catalogue closure returns control to JQt; its normal Exit owns that process.
        workerlog.close();guilog.close()
    if args.smoke and not (session/'smoke-pass').exists():
        raise RuntimeError('JQt smoke failed; inspect private runtime logs')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path)
    parser.add_argument('--kind',choices=['archive','active'],default='archive')
    parser.add_argument('--archive-database',type=Path)
    parser.add_argument('--active-database',type=Path)
    parser.add_argument('--runtime-directory',type=Path,help='Existing private output folder outside the repository/scan target')
    parser.add_argument('--catalogue-directory',type=Path,default=scan_ui.default_directory(),help='Persistent private catalogue storage (default: LocalAppData/DriveCatalogue/catalogues)')
    parser.add_argument('--j-bin',type=Path,default=J_BIN)
    parser.add_argument('--smoke',action='store_true',help=argparse.SUPPRESS)
    launch(parser.parse_args())
