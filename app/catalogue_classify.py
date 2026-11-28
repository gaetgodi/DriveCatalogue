"""DC6A advisory classification of catalogued file occurrences.

Classification is ADVISORY ONLY.  It never excludes, hides, moves or deletes anything and no later stage may treat a category
as permission to skip a file.  It is computed from catalogue metadata (directory path, file name, extension) and is never
stored in a catalogue or a portable browser index.

Every file occurrence receives exactly one rule: the FIRST rule in RULES (a fixed, documented precedence) whose condition
matches.  Directory context is evidence stronger than a bare extension, so context rules precede extension rules, and the
more specific context precedes the more general one.  The rule's id and explanation travel with every result.

Inputs (all case-folded exactly as the browser index folds them, see catalogue_browse.fold):
  full   directory path relative to the volume root: scope root + directory, '/'-separated, no leading/trailing '/'
  ext    extension of the file name including the dot ('' if none; a leading dot alone is not an extension)
  name   file name, but only when it is one of SPECIAL_NAMES or starts with a SPECIAL_PREFIXES entry ('' otherwise)
Rule matching therefore depends only on (full, ext, special) which is what lets the inventory classify by SQL GROUP BY over
(directory, extension, special) instead of per file.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

CLASSIFIER_VERSION = 1

CATEGORIES = (
    ('system', 'Operating system and system files'),
    ('applications', 'Installed applications'),
    ('documents', 'Documents and spreadsheets'),
    ('images', 'Photographs and images'),
    ('media', 'Audio and video'),
    ('development', 'Software development'),
    ('email', 'Email and correspondence'),
    ('archives', 'Archives and backups'),
    ('temporary', 'Temporary files and caches'),
    ('unclassified', 'Unclassified'),
)
CATEGORY_NAMES = dict(CATEGORIES)

# Names whose meaning does not depend on the folder (matched on the case-folded name).
SPECIAL_NAMES = frozenset({
    'pagefile.sys', 'hiberfil.sys', 'swapfile.sys', 'ntuser.dat', 'ntuser.ini', 'desktop.ini', 'thumbs.db', 'ehthumbs.db',
    '.ds_store', 'iconcache.db', 'bootmgr', 'bootnxt', 'boot.ini', 'ntldr', 'ntdetect.com'})
SPECIAL_PREFIXES = ('~$',)   # Office owner/lock files; also 'ntuser.dat.log1' style names are caught by the 'ntuser.dat' prefix below
SPECIAL_PREFIXES = SPECIAL_PREFIXES + ('ntuser.dat',)


def special_of(name_k: str) -> str:
    """The `special` feature of a folded file name ('' for ordinary names)."""
    if name_k in SPECIAL_NAMES:
        return name_k
    for prefix in SPECIAL_PREFIXES:
        if name_k.startswith(prefix):
            return prefix
    return ''


def special_sql(column='f.name_k') -> str:
    """The same feature as an SQL expression, so the grouping can run inside SQLite."""
    names = ','.join("'" + n.replace("'", "''") + "'" for n in sorted(SPECIAL_NAMES))
    cases = ' '.join(f"WHEN substr({column},1,{len(p)})='{p}' THEN '{p}'" for p in SPECIAL_PREFIXES)
    return f"CASE WHEN {column} IN ({names}) THEN {column} {cases} ELSE '' END"


# ---- extension vocabularies --------------------------------------------------------------------------------------------
def _exts(text: str) -> frozenset:
    return frozenset('.' + e for e in text.split())


EXT_EMAIL = _exts('pst ost eml msg mbox emlx dbx mbx wab nsf eudora tbb')
# Historical APL and J: sources, workspaces, transfer files.  Kept visible and never treated as low value.
EXT_APL_J = _exts('apl dyalog dws dcf dyapp aplf aplc apln apli aplo atf aws w3 sf ijs ijt ijx ijp ijl ijf')
EXT_ARCHIVE = _exts('zip zipx rar 7z tar gz tgz bz2 xz lz lzma zst cab iso img cue nrg mdf vhd vhdx vmdk vdi qcow2 wim swm '
                    'bak bkf bkp tib tibx gho ghs v2i qic arc arj lzh lha ace dmg sit sitx')
EXT_IMAGE = _exts('jpg jpeg jpe jfif png gif bmp dib tif tiff heic heif webp avif raw cr2 cr3 crw nef nrw arw srf sr2 dng orf rw2 '
                  'raf pef srw psd psb xcf kra ai eps svg svgz wmf emf ico cur pcx tga ppm pgm pbm')
EXT_MEDIA = _exts('mp3 wav wma flac aac m4a m4b ogg oga opus aif aiff aifc mid midi kar amr ape wv mka ra '
                  'mp4 m4v mov avi wmv mkv flv webm mpg mpeg mpe vob m2ts mts 3gp 3g2 ogv divx asf rm rmvb au aax aa')
EXT_DOCUMENT = _exts('doc docx docm dot dotx dotm xls xlsx xlsm xlsb xlt xltx xltm csv ppt pptx pptm pps ppsx pot potx odt ods odp odg '
                     'ott ots rtf pdf txt wpd wps wri pages numbers tex epub mobi azw azw3 djvu xps oxps ps md rst '
                     'htm html mht mhtml chm hlp one vsd vsdx pub mpp accdt')
EXT_DEVELOPMENT = _exts('py pyw pyi pyx ipynb js mjs cjs jsx ts tsx java class jar c h cc cpp cxx hpp hxx cs vb vbs go rs php rb pl pm '
                        'sh bash zsh bat cmd ps1 psm1 sql json xml xsl xslt yml yaml toml css scss less sln csproj vbproj vcxproj '
                        'gradle mk cmake asm s f for f90 f95 pas dpr dfm lua r rmd swift kt kts scala hs ml mli lisp el clj erl ex '
                        'exs dart nim zig vue svelte qml ui pro pri obj o a lib pdb map idb ilk exp lst tcl awk sed gitignore '
                        'gitattributes editorconfig dockerfile makefile pyc')
EXT_TEMPORARY = _exts('tmp temp cache crdownload part partial download swp swo swn bak~ old chk gid dmp mdmp log etl ithmb wdseml')
EXT_EXECUTABLE = _exts('exe dll msi msp msu ocx sys drv cpl scr com ax mui nls tlb ini cfg inf manifest cat mum lnk url ttf otf pak')

# Everything the classifier knows an extension for; an extension outside this set is reported as "not recognised"
# (it is still counted, listed and classified by directory context if any rule matches).
RECOGNISED_EXTENSIONS = frozenset().union(EXT_EMAIL, EXT_APL_J, EXT_ARCHIVE, EXT_IMAGE, EXT_MEDIA, EXT_DOCUMENT, EXT_DEVELOPMENT,
                                          EXT_TEMPORARY, EXT_EXECUTABLE)

# ---- directory contexts (segments are case-folded) -------------------------------------------------------------------------
TEMP_SEGMENTS = frozenset({
    'temp', 'tmp', 'cache', 'caches', '.cache', 'inetcache', 'temporary internet files', 'webcache', 'code cache', 'gpucache',
    'shadercache', 'crashdumps', 'crash reports', 'minidump', 'thumbnails', '__pycache__', '.pytest_cache', '.mypy_cache',
    '.gradle', '.npm', '.nuget', 'prefetch', 'windows.old.temp', 'softwaredistribution', '$recycle.bin', 'recycler', 'recycled'})
DEV_SEGMENTS = frozenset({'.git', '.svn', '.hg', 'node_modules', 'site-packages', '.venv', 'venv', '.tox', '.idea', '.vscode',
                          'bower_components', '.vs'})
OS_TOP = frozenset({'windows', 'windows.old', '$windows.~bt', '$windows.~ws', 'recovery', 'boot', 'efi', 'perflogs', '$sysreset',
                    '$winreagent', 'config.msi', 'msocache', 'system volume information', 'winnt', '$getcurrent'})
APP_TOP = frozenset({'program files', 'program files (x86)', 'programdata', 'windowsapps', 'msys64', 'cygwin',
                     'cygwin64'})
BACKUP_SEGMENTS = frozenset({'windowsimagebackup', 'filehistory', 'backup.mbak', 'previous versions', 'ghost images'})
MAIL_SEGMENTS = frozenset({'thunderbird', 'eudora', 'pegasus mail', 'outlook express', 'windows live mail', 'foxmail', 'mailbird'})
MAIL_PROFILE_EXT = frozenset({'', '.msf', '.mab', '.sbd', '.dat', '.sqlite', '.json', '.mdb', '.idx', '.toc', '.mbx'})


@dataclass(frozen=True)
class Rule:
    id: str
    category: str
    basis: str          # 'name', 'directory' or 'extension'
    explanation: str


def _rules():
    r = []

    def add(rid, category, basis, explanation):
        r.append(Rule(rid, category, basis, explanation))
    add('R01', 'system', 'name', 'Well-known operating-system file name (page file, hibernation file, boot files, user registry hive, desktop.ini).')
    add('R02', 'temporary', 'name', 'Cache or lock file by name (Thumbs.db, icon caches, .DS_Store, Office "~$" owner files).')
    add('R03', 'temporary', 'directory', 'Inside a temporary, cache or recycle folder (temp, cache, INetCache, $RECYCLE.BIN, __pycache__ ...). Folder context outranks the file type.')
    add('R04', 'system', 'directory', 'Inside System Volume Information or another protected system-state folder.')
    add('R05', 'development', 'directory', 'Inside a source-control or tool-managed folder (.git, .svn, node_modules, site-packages, virtual environment, IDE folder).')
    add('R06', 'archives', 'directory', 'Inside a backup-tool folder (Windows image backup, File History, previous versions).')
    add('R07', 'system', 'directory', 'Inside an operating-system folder at the top of the volume (Windows, Windows.old, Recovery, Boot, EFI ...).')
    add('R08', 'email', 'extension', 'Mail store or message format (PST, OST, EML, MSG, MBOX ...). Kept visible even inside application folders.')
    add('R09', 'development', 'extension', 'Historical APL or J source, workspace or transfer format (.apl .dyalog .dws .atf .aws .ijs .ijt ...). Kept visible even inside application folders.')
    add('R10', 'email', 'directory', 'Inside a mail-client profile folder (Thunderbird, Eudora, Outlook Express, Windows Live Mail ...) with a mail-store file type or no extension.')
    add('R11', 'applications', 'directory', 'Inside an application location (Program Files, ProgramData, AppData, Application Data, WindowsApps).')
    add('R12', 'system', 'extension', 'Executable or driver type (.sys .drv .cpl .scr ...) with no folder context; low confidence.')
    add('R13', 'applications', 'extension', 'Executable, installer or application-support type (.exe .dll .msi .ini .manifest .ttf ...) with no folder context; low confidence, may be a personal program or download.')
    add('R14', 'archives', 'extension', 'Archive, disc/disk image or backup file type (.zip .rar .7z .iso .vhd .bak ...).')
    add('R15', 'images', 'extension', 'Photograph or image file type (.jpg .png .tif .heic, camera RAW, .psd, vector images ...).')
    add('R16', 'media', 'extension', 'Audio or video file type (.mp3 .wav .flac .mp4 .mov .avi .mkv ...).')
    add('R17', 'documents', 'extension', 'Document, spreadsheet, presentation, e-book or text file type (.doc .xlsx .pdf .txt .html ...).')
    add('R18', 'development', 'extension', 'Source code, build, configuration-as-code or developer artefact type (.py .js .c .java .json .xml .sql ...).')
    add('R19', 'temporary', 'extension', 'Temporary, partial-download, log or crash-dump file type (.tmp .part .crdownload .log .dmp ...).')
    add('R99', 'unclassified', 'extension', 'No rule matches. The file is kept visible as unclassified; an unknown extension is never treated as unimportant.')
    return tuple(r)


RULES = _rules()
RULE = {r.id: r for r in RULES}


def explain(rule_id: str) -> str:
    rule = RULE[rule_id]
    return f'{rule_id} [{CATEGORY_NAMES[rule.category]}; evidence: {rule.basis}] {rule.explanation}'


@lru_cache(maxsize=200_000)
def _context(full: str) -> tuple:
    """Directory-only facts for a folded directory path: (temp, dev, backup, os_top, app, mail, system_state)."""
    segs = tuple(s for s in full.split('/') if s) if full else ()
    first = segs[0] if segs else ''
    temp = any(s in TEMP_SEGMENTS for s in segs) or any(s.endswith('\\temp') for s in segs)
    dev = any(s in DEV_SEGMENTS for s in segs)
    backup = any(s in BACKUP_SEGMENTS for s in segs)
    os_top = first in OS_TOP and first != 'system volume information'
    system_state = first == 'system volume information'
    app = (first in APP_TOP
           or (first == 'users' and len(segs) >= 3 and segs[2] == 'appdata')
           or (first == 'documents and settings' and len(segs) >= 3 and segs[2] in ('application data', 'local settings'))
           or 'appdata' in segs[:4] or 'program files' in segs[:3] or 'program files (x86)' in segs[:3])
    mail = any(s in MAIL_SEGMENTS for s in segs)
    return temp, dev, backup, os_top, app, mail, system_state


def classify(full: str, ext: str, special: str = '') -> str:
    """The id of the first matching rule for a (folded directory path, extension, special-name) combination."""
    if special:
        if special in ('thumbs.db', 'ehthumbs.db', '.ds_store', 'iconcache.db', '~$'):
            return 'R02'
        return 'R01'
    temp, dev, backup, os_top, app, mail, system_state = _context(full)
    if temp:
        return 'R03'
    if system_state:
        return 'R04'
    if dev:
        return 'R05'
    if backup:
        return 'R06'
    if os_top:
        return 'R07'
    if ext in EXT_EMAIL:
        return 'R08'
    if ext in EXT_APL_J:
        return 'R09'
    if mail and ext in MAIL_PROFILE_EXT:
        return 'R10'
    if app:
        return 'R11'
    if ext in ('.sys', '.drv', '.cpl', '.scr', '.mui', '.nls'):
        return 'R12'
    if ext in EXT_EXECUTABLE:
        return 'R13'
    if ext in EXT_ARCHIVE:
        return 'R14'
    if ext in EXT_IMAGE:
        return 'R15'
    if ext in EXT_MEDIA:
        return 'R16'
    if ext in EXT_DOCUMENT:
        return 'R17'
    if ext in EXT_DEVELOPMENT:
        return 'R18'
    if ext in EXT_TEMPORARY:
        return 'R19'
    return 'R99'


def category_of(rule_id: str) -> str:
    return RULE[rule_id].category


def rules_for_category(category: str) -> tuple:
    return tuple(r.id for r in RULES if r.category == category)


def sql_function(scope_root: str):
    """A deterministic SQLite function classify(dir_k, ext, name_k) -> rule id, for drill-down filters (per-row evaluation,
    cached per distinct (directory, extension, special) so a repeated combination costs one dictionary lookup)."""
    prefix = (scope_root.strip('/').lower() + '/') if scope_root.strip('/') else ''
    cache: dict = {}

    def fn(dir_k, ext, name_k):
        special = special_of(name_k)
        key = (dir_k, ext, special)
        hit = cache.get(key)
        if hit is None:
            full = (prefix + dir_k).strip('/') if dir_k else prefix.strip('/')
            hit = cache[key] = classify(full, ext, special)
        return hit
    return fn
