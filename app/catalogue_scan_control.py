"""Scan-dialog metadata, private catalogue registry and confirmation binding.

This module never scans, hashes source files, or probes storage hardware.
Volume GUIDs/serials are evidence; only an explicit owner assertion reuses IDs.
"""
from contextlib import closing
import ctypes
from ctypes import wintypes
import datetime as dt
import json
import os
from pathlib import Path, PureWindowsPath
import sqlite3
import socket
import threading
import uuid


def default_directory():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home()/'.local/share')))/'DriveCatalogue'/'catalogues'


def write_json(path, value):
    temporary=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
        os.replace(temporary,path)
    finally:
        temporary.unlink(missing_ok=True)


def destination_exists(path):
    return any(Path(str(path)+suffix).exists() for suffix in ('','-wal','-shm','-journal','.scanner-lock'))


def writable_directory(path):
    """Check directory create permission without creating a file or sidecar."""
    if os.name != 'nt':
        if not os.access(path, os.W_OK):
            raise PermissionError('Catalogue folder is not writable')
        return
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    drive_type=kernel.GetDriveTypeW
    drive_type.argtypes=[wintypes.LPCWSTR];drive_type.restype=wintypes.UINT
    if drive_type(str(Path(path).anchor))==4:
        raise ValueError('Choose a local catalogue folder inside this Windows system. Network and VirtualBox shared folders do not support the required SQLite WAL workflow.')
    create=kernel.CreateFileW
    create.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
    create.restype=wintypes.HANDLE
    close=kernel.CloseHandle
    close.argtypes=[wintypes.HANDLE];close.restype=wintypes.BOOL
    # FILE_ADD_FILE, all sharing, OPEN_EXISTING, directory/no-follow flags.
    handle=create(str(path),2,7,None,3,0x02200000,None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    if not close(handle):
        raise ctypes.WinError(ctypes.get_last_error())


def storage_error(exc, database):
    """Retain native SQLite/Windows details; never convert failure to success."""
    detail=str(exc)
    if isinstance(exc,sqlite3.Error):
        detail+=f" [{getattr(exc,'sqlite_errorname','SQLite error')}; code {getattr(exc,'sqlite_errorcode','unavailable')}]"
    return (f'Catalogue could not be created or updated at {database}.\n{detail}\n'
            'Check available space, folder permissions and storage availability. SQLite also needs '
            'working journal/WAL sidecars. For a new baseline, use Browse… to choose a local folder and another new '
            '.sqlite file, then Preview Scan again. Your source and scan configuration are retained. '
            'An incomplete destination may remain; existing files will not be overwritten.')


def path_within(path, directory):
    """Canonical Windows containment, including case, separators and boundaries.

    Resolve existing parents before comparing (including junction aliases).
    Preview additionally rejects link/junction traversal via checked_path.
    """
    return PureWindowsPath(Path(path).resolve()).is_relative_to(
        PureWindowsPath(Path(directory).resolve()))


def propose_database(directory, target, repository):
    """Independent of the currently open database; exclusive creation happens later."""
    letter=Path(target).drive[:1].upper() if target else ''
    # Pure drive spelling also works in synthetic tests without touching that drive.
    if len(target)>=2 and target[1]==':': letter=target[0].upper()
    parents=[Path(directory),default_directory(),repository.parent/'drive-catalogue-data']
    for parent in parents:
        parent=parent.resolve()
        if path_within(parent,repository) or (target and path_within(parent,target)): continue
        parent.mkdir(parents=True,exist_ok=True)
        parent=parent.resolve(strict=True)
        if path_within(parent,repository) or (target and path_within(parent,target)): continue
        for _ in range(5):
            candidate=parent/f'inventory-{letter or "new"}-{uuid.uuid4().hex}.sqlite'
            if not destination_exists(candidate): return str(candidate)
    raise ValueError('Choose an alternative catalogue location outside the scanned directory tree')


def connected_drives(identity):
    """Enumerate local Windows mount letters, then read ordinary volume metadata."""
    if os.name!='nt': return []
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.GetLogicalDriveStringsW.argtypes=[wintypes.DWORD,wintypes.LPWSTR]
    kernel.GetLogicalDriveStringsW.restype=wintypes.DWORD
    kernel.GetDriveTypeW.argtypes=[wintypes.LPCWSTR]
    kernel.GetDriveTypeW.restype=wintypes.UINT
    length=kernel.GetLogicalDriveStringsW(0,None)
    if not length: raise ctypes.WinError(ctypes.get_last_error())
    buffer=ctypes.create_unicode_buffer(length+1)
    used=kernel.GetLogicalDriveStringsW(len(buffer),buffer)
    if not used or used>=len(buffer): raise OSError('Drive list changed; refresh connected drives')
    result=[]
    for root in buffer[:used].split('\0'):
        # DRIVE_REMOVABLE, DRIVE_FIXED and DRIVE_CDROM.  Optical media is a
        # readable source even though it is normally not writable.
        if not root or kernel.GetDriveTypeW(root) not in (2,3,5): continue
        try:
            evidence=identity(root)
            size=evidence.get('capacity')
            capacity=f'{size:,} bytes ({size/1024**3:.1f} GiB)' if size is not None else 'capacity unavailable'
            label=f"{root} | {evidence.get('label') or '(unlabelled)'} | {capacity} | {evidence.get('filesystem') or 'filesystem unavailable'}"
            result.append(dict(root=root,label=label,identity=evidence))
        except OSError as exc:
            result.append(dict(root=root,label=f'{root} | unavailable: {exc}',identity=None))
    return result


def identity_key(evidence):
    # Ignore free space and mutable volume labels when checking for a swap.
    return tuple(evidence.get(k) for k in
                 ('volume_guid','serial','filesystem','capacity','drive_type','media_fingerprint'))


def guid_key(value):
    return value.strip().rstrip('\\/').casefold()


INPUT_FIELDS=('mode','target','database','catalogue_id','identity_asserted')


def bound_inputs(request):
    result={key:str(request.get(key,'')) for key in INPUT_FIELDS}
    if request.get('baseline_source'): result['baseline_source']=str(request['baseline_source'])
    return result


def validate_start(plan, request):
    if request.get('nonce')!=plan['nonce'] or bound_inputs(request)!=plan['inputs']:
        raise ValueError('Target, catalogue or destination changed; use Preview Scan again')
    if request.get('confirmation')!=plan['confirmation']:
        raise ValueError('The exact previewed target and database must be confirmed')


def read_registrations(database):
    from active_inventory import active_header
    database=Path(database).resolve(strict=True)
    active_header(database)  # Reject archives before SQLite can open their sidecars.
    with closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('PRAGMA query_only=ON');db.row_factory=sqlite3.Row
        if [r[0] for r in db.execute('SELECT DISTINCT schema_version FROM inventory')]!=[2]:
            raise ValueError('Unsupported active catalogue schema; no migration was attempted')
        rows=db.execute('SELECT s.inventory_id,s.scope_id,s.volume_id,s.mount_id,m.computer_id,p.name AS computer_name,'
            'm.path AS old_mount,sc.relative_root,sc.exclusions,s.status,s.started_at,'
            'v.filesystem,v.case_sensitive FROM scan s '
            'JOIN mount m USING(mount_id) JOIN computer p USING(computer_id) JOIN scan_scope sc USING(scope_id) '
            'JOIN volume v USING(volume_id) '
            'WHERE s.inventory_id=(SELECT inventory_id FROM local_owner) AND s.rowid=(SELECT max(x.rowid) FROM scan x '
            'WHERE x.scope_id=s.scope_id AND x.inventory_id=s.inventory_id)').fetchall()
        result=[]
        for row in rows:
            entry=dict(row)
            evidence=list(db.execute('SELECT kind,value FROM volume_evidence WHERE volume_id=?',(row['volume_id'],)))
            guids=sorted({value for kind,value in evidence if kind in ('windows_volume_guid','volume_guid','windows_volume_name','volume_name')})
            serials=sorted({value for kind,value in evidence if kind in ('windows_volume_serial','volume_serial')})
            fingerprints=sorted({value for kind,value in evidence if kind=='optical_media_fingerprint'})
            entry['volume_guid']=guids[0] if len(guids)==1 else ''
            entry['serial']=serials[0] if len(serials)==1 else ''
            entry['media_fingerprint']=fingerprints[0] if len(fingerprints)==1 else ''
            entry['optical']=str(row['filesystem'] or '').upper() in ('CDFS','UDF')
            entry['identity_conflicts']=len(guids)>1 or len(serials)>1 or len(fingerprints)>1
            drives=db.execute('SELECT DISTINCT d.drive_id,d.label FROM drive d JOIN volume_extent e USING(drive_id) WHERE e.volume_id=? AND e.valid_to IS NULL ORDER BY d.drive_id',(row['volume_id'],)).fetchall()
            entry['drive_ids']=[r[0] for r in drives]
            entry['drive_labels']=[r[1] for r in drives]
            entry['database']=str(database)
            entry['id']=str(uuid.uuid5(uuid.NAMESPACE_URL,str(database).casefold()+'#'+row['scope_id']))
            entry['label']=(f"{row['computer_name']} | {', '.join(entry['drive_labels']) or 'unmapped physical drive'} | "
                            f"{row['relative_root'] or '(root scope)'} | {database.name}")
            result.append(entry)
        return result


class CatalogueRegistry:
    def __init__(self, directory):
        self.directory=Path(directory).resolve()
        self.directory.mkdir(parents=True,exist_ok=True)
        self.path=self.directory/'catalogues.json'
        self.entries=[]
        self.lock=threading.RLock()
        if self.path.exists():
            data=json.loads(self.path.read_text(encoding='utf-8'))
            if data.get('version')!=1 or not isinstance(data.get('catalogues'),list):
                raise ValueError('Unsupported catalogue registry; existing registry was not replaced')
            self.entries=data['catalogues']

    def remember(self, database, *, asserted_identity=None, scope=None):
        with self.lock:
            return self._remember(database,asserted_identity=asserted_identity,scope=scope)

    def _remember(self, database, *, asserted_identity=None, scope=None):
        fresh=read_registrations(database)
        previous={r['id']:r for r in self.entries}
        for row in fresh:
            old=previous.get(row['id'],{})
            for key in ('owner_volume_guid','owner_serial','owner_media_fingerprint',
                        'owner_identity_reliable','owner_asserted_at','baseline_source'):
                if key in old: row[key]=old[key]
            if asserted_identity and row['scope_id']==scope:
                row.update(owner_volume_guid=asserted_identity.get('volume_guid',''),
                           owner_serial=str(asserted_identity.get('serial','')),
                           owner_media_fingerprint=asserted_identity.get('media_fingerprint',''),
                           owner_identity_reliable=bool(asserted_identity.get('identity_reliable',False)),
                           owner_asserted_at=dt.datetime.now(dt.timezone.utc).isoformat())
            previous[row['id']]=row
        self.entries=list(previous.values())
        write_json(self.path,dict(version=1,catalogues=self.entries))
        return fresh

    def candidates(self, identity):
        if not identity: return []
        # A volume mount GUID identifies the optical device/mount, not the
        # inserted disc.  Never auto-select a catalogue for optical media.
        if identity.get('drive_type')==5 or not identity.get('identity_reliable',True):
            return []
        result=[]
        for row in self.entries:
            if row.get('identity_conflicts'): continue
            guid=row.get('volume_guid') or row.get('owner_volume_guid')
            serial=row.get('serial') or row.get('owner_serial')
            if guid and guid_key(guid)==guid_key(identity['volume_guid']) and (not serial or str(serial)==str(identity['serial'])):
                result.append(row)
        return result

    def select(self, identifier):
        rows=[r for r in self.entries if r['id']==identifier]
        if len(rows)!=1: raise ValueError('Choose a registered catalogue explicitly')
        row=rows[0]
        # Re-read authoritative registration; the private JSON is only a directory.
        fresh=[r for r in read_registrations(row['database']) if r['scope_id']==row['scope_id']]
        if len(fresh)!=1 or any(fresh[0][key]!=row[key] for key in ('inventory_id','volume_id','computer_id','drive_ids')):
            raise ValueError('Recorded identity changed; reopen the catalogue and resolve the registration')
        return {**row,**fresh[0]}


_RESERVED={'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}


def suggest_catalogue_name(target, label='', directory=''):
    """Suggested new-catalogue filename from the volume and scan root; never renames or overwrites anything."""
    import re
    parts=PureWindowsPath(str(target)).parts
    drive=(parts[0].rstrip('\\/:') if parts else '') or 'Drive'
    folders=[p for p in parts[1:] if p not in ('\\','/')]
    volume=(label or '').strip() or f'Drive-{drive}'
    pieces=[volume]+(folders[-2:] if folders else [drive+'-whole'] if label else [])
    base='-'.join(pieces)
    base=re.sub(r'[<>:"/\\|?*\x00-\x1f]+','-',base)
    base=re.sub(r'\s+','-',base)
    base=re.sub(r'-{2,}','-',base).strip(' .-')[:60].rstrip(' .-') or 'Catalogue'
    if base.upper() in _RESERVED: base+='-catalogue'
    name=base+'.sqlite'
    if directory:
        folder=Path(directory)
        n=2
        while (folder/name).exists() or (folder/(name+'-wal')).exists():
            name=f'{base}-{n}.sqlite';n+=1
    return name


def registration_summary(record):
    labels=', '.join(record.get('drive_labels',[])) or 'recorded physical-drive registration'
    identity_note=('Optical media: the drive and inserted disc are separate; select the catalogue explicitly.\n'
                   if record.get('optical') else '')
    return (f"Registered computer: {record['computer_name']}\nPhysical drive: {labels}\n"+identity_note+
            f"Registered volume at {record['old_mount']}; scope: {record['relative_root'] or '(root scope)'}.\n"
            'Confirm that this is the same computer, physical drive and volume. '
            'Matching volume evidence is not proof of physical identity; clones may share it. '
            'Identity details shows the complete UUIDs and evidence.')


def identity_details(registration, evidence):
    return 'Complete registration and connected-volume evidence (not inferred physical identity):\n'+json.dumps(
        dict(current_computer=socket.gethostname(),registration=registration,connected_volume=evidence),ensure_ascii=False,indent=2)


def format_preview(plan):
    evidence=plan['identity'];registered=plan.get('registration')
    if registered:
        optical=('Optical identity is not globally unique. The selected catalogue and exact media fingerprint were checked; '
                 'owner confirmation is still required.\n' if evidence.get('drive_type')==5 else '')
        return ('Operation: Refresh\n'+f"Current computer: {plan.get('computer',socket.gethostname())}\n"+registration_summary(registered)+'\n'
                f"Connected volume: {evidence.get('label') or '(unlabelled)'} | {evidence.get('filesystem') or 'unknown filesystem'}\n"
                f"Exact scan root: {plan['target']}\nRegistered catalogue (fixed): {plan['database']}\n"
                'Destination exists: Yes — append scan history only.\n'
                'The registered catalogue cannot be changed during Refresh.\n'
                +optical+'Owner explicitly confirms the reused computer/physical drive/volume registration.\n'
                'Metadata only: no content reads, hashing or source-file changes.\n'
                'Links/reparse points are not followed. Inaccessible/unobserved locations remain uncertain; '
                'partial coverage cannot prove deletion.\n'
                + ('Mount letter changed: a new mount observation will be appended only after confirmation.\n' if plan.get('new_mount') else ''))
    capacity=evidence.get('capacity')
    physical=(', '.join(registered['drive_ids']) or 'not recorded; owner assertion required') if registered else 'new owner-asserted UUID(s); no hardware reconciliation'
    header=('Operation: '+('New Scan' if plan['mode']=='new' else 'Refresh')+'\n'
            f"Selected drive: {plan['drive_root']}\nVolume label: {evidence.get('label') or '(unlabelled)'}\n")
    header+=f'Capacity: {capacity:,} volume bytes\n' if capacity is not None else 'Capacity: unavailable\n'
    origin=plan.get('inputs',{}).get('baseline_source')
    if origin:
        header+=f'Historical catalogue preserved: {origin}\nA separate baseline will be established; recorded historical identity and coverage are not inferred.\n'
    return header + (
        f"Filesystem: {evidence.get('filesystem') or 'unknown'}\nCurrent computer: {plan['computer']}\n"
        + (f"Registered computer: {registered['computer_name']} [{registered['computer_id']}]\nRecorded volume UUID: {registered['volume_id']}\n" if registered else '')
        + f"Recorded physical drive UUID(s): {physical}\n"
        f"Connected volume evidence: {evidence['volume_guid']} / serial {evidence['serial']}\n"
        + (f"Optical media fingerprint: {evidence.get('media_fingerprint') or 'unavailable'}; "
           f"manifest entries: {evidence.get('media_entry_count',0):,}; "
           f"identity read errors: {evidence.get('media_identity_errors',0):,}.\n"
           if evidence.get('drive_type')==5 else '') +
        f"Exact scan root: {plan['target']}\nDestination SQLite database: {plan['database']}\n"
        f"Destination exists: {'Yes — append scan history only' if plan['mode']=='refresh' else 'No — exclusive new creation'}\n"
        f"Scope: {plan['scope'] or 'new scope'}; includes descendants; links/reparse points are not followed.\n"
        'Coverage: inaccessible/unobserved locations remain uncertain; partial coverage cannot prove deletion.\n'
        'Metadata only: no content reads, hashing or source-file changes.\n'
        'Identity warning: volume evidence is not proof of physical identity; clones may share identifiers.\n'
        + ('Owner explicitly confirms the reused computer/physical drive/volume registration.\n' if registered else '')
        + ('Mount letter changed: a new mount observation will be appended only after confirmation.\n' if plan.get('new_mount') else ''))


def format_status(value):
    status=value.get('status','waiting')
    labels=dict(starting='Checking the confirmed drive',running='Scanning metadata',cancelling='Stopping safely',completed='Scan complete',partial='Scan finished with incomplete coverage',
                cancelled='Scan cancelled; earlier published state preserved',failed='Could not continue',prepared='Ready for confirmation')
    text=labels.get(status,status)
    if 'records' in value: text+=f"\nRecorded observations so far: {value['records']:,}"
    if 'errors' in value: text+=f"\nRecorded errors: {value['errors']:,}"
    if value.get('message'): text+='\n'+value['message']
    if value.get('counts'): text+='\n'+', '.join(f'{key}: {count:,}' for key,count in value['counts'].items())
    for error in value.get('error_details',[]): text+=f"\n{error['relative_path']}: {error['message']}"
    return text
