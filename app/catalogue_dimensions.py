"""DC6B independent classification dimensions: CONTENT TYPE, STORAGE CONTEXT and EXTENSION PLAUSIBILITY.

These sit beside (and never replace) the DC6A advisory classification in catalogue_classify.  All three are ADVISORY: they are
computed from catalogue metadata only (folded directory path, folded extension, a few special names), they never modify a
catalogue or an index, and by themselves they never hide or discard a file.  Only an explicit selection rule (catalogue_selection)
can mark a file Include / Exclude / Review, and that is a separate, reversible, explained decision.

CONTENT TYPE answers "what kind of data is this?" and depends only on the file (extension / special name), never on where it
lies.  A photograph stays a photograph inside a backup folder.

STORAGE CONTEXT answers "where does it live?" and depends only on the directory path (plus a few file-level system/temporary
names).  It is a SET of attributes (a File History copy of an AppData folder is both); the PRIMARY context is the first
attribute in CONTEXT_PRECEDENCE, which is what reconciling totals use, so primary totals never double count.

EXTENSION CLASS is a purely descriptive judgement of an extension string: recognised / plausible / unusual / none.
"""
from __future__ import annotations

import re
from functools import lru_cache

import catalogue_classify as cc

DIMENSIONS_VERSION = 1

# --------------------------------------------------------------------------------------------------------- content type
CONTENT_TYPES = (
    ('documents', 'Documents and spreadsheets'),
    ('images', 'Photographs and images'),
    ('media', 'Audio and video'),
    ('development', 'Software development'),
    ('apl_j', 'Historical APL and J applications and workspaces'),
    ('email', 'Email and correspondence'),
    ('database', 'Database and application data'),
    ('archive', 'Archive containers and disk images'),
    ('executable', 'Executables and application components'),
    ('unclassified', 'Unclassified content'),
)
CONTENT_NAMES = dict(CONTENT_TYPES)
CONTENT_INDEX = {c: i for i, (c, _) in enumerate(CONTENT_TYPES)}

EXT_DATABASE = cc._exts('mdb accdb accde accdr mde mda ldb laccdb db sqlite sqlite3 db3 s3db sdb sdf dbf dbt fdb gdb frm myd myi ibd '
                        'ndf ldf edb mdx cdx ntx idx wk1 wk3 wks dif dsn udl rdb realm kdbx')
# precedence between content types for an extension that several vocabularies share: first wins
_CONTENT_SETS = (('apl_j', cc.EXT_APL_J), ('email', cc.EXT_EMAIL), ('database', EXT_DATABASE), ('archive', cc.EXT_ARCHIVE),
                 ('images', cc.EXT_IMAGE), ('media', cc.EXT_MEDIA), ('documents', cc.EXT_DOCUMENT),
                 ('development', cc.EXT_DEVELOPMENT), ('executable', cc.EXT_EXECUTABLE))
_EXT_CONTENT = {}
for _cid, _set in _CONTENT_SETS:
    for _e in _set:
        _EXT_CONTENT.setdefault(_e, _cid)


def content_of(ext: str, special: str = '') -> str:
    """Content type id of a (folded extension, special-name) pair.  Depends only on the file, never on the directory."""
    if special and special not in ('~$',):
        return 'executable' if special in ('pagefile.sys', 'hiberfil.sys', 'swapfile.sys', 'bootmgr', 'ntldr', 'ntdetect.com', 'bootnxt') \
            else 'unclassified'
    return _EXT_CONTENT.get(ext, 'unclassified')


# ------------------------------------------------------------------------------------------------------- storage context
CONTEXTS = (          # (id, bit, title) in PRECEDENCE order: the primary context is the first attribute present
    ('temp', 1, 'Temporary files and caches'),
    ('devtool', 2, 'Source-control and development-tool environments'),
    ('filehistory', 4, 'Windows FileHistory'),
    ('backup', 8, 'Historical backup'),
    ('os', 16, 'Operating-system environment'),
    ('installed_app', 32, 'Installed application environment'),
    ('appdata', 64, 'Application data'),
    ('user', 128, 'Ordinary user data'),
)
UNCLASSIFIED_CONTEXT = ('unclassified', 'Unclassified context')
CONTEXT_NAMES = {c: t for c, _, t in CONTEXTS}
CONTEXT_NAMES['unclassified'] = UNCLASSIFIED_CONTEXT[1]
CONTEXT_BIT = {c: b for c, b, _ in CONTEXTS}
CONTEXT_ORDER = tuple(c for c, _, _ in CONTEXTS) + ('unclassified',)

TEMP_EXT_STRICT = cc._exts('tmp temp crdownload part partial download swp swo swn chk gid')
OS_TOP_STRICT = frozenset({'windows', 'winnt', 'boot', 'efi', 'recovery', 'perflogs', '$sysreset', '$winreagent', 'config.msi',
                           'msocache', '$windows.~bt', '$windows.~ws', '$getcurrent', 'system volume information'})
OS_FILE_NAMES = frozenset({'pagefile.sys', 'hiberfil.sys', 'swapfile.sys', 'ntuser.dat', 'ntuser.ini', 'desktop.ini', 'bootmgr',
                           'bootnxt', 'boot.ini', 'ntldr', 'ntdetect.com'})
TEMP_FILE_NAMES = frozenset({'thumbs.db', 'ehthumbs.db', '.ds_store', 'iconcache.db', '~$'})
APP_ANY_SEGMENTS = frozenset({'program files', 'program files (x86)', 'programdata', 'windowsapps'})
APPDATA_SEGMENTS = frozenset({'appdata', 'application data', 'local settings'})
BACKUP_NAME_SEGMENTS = frozenset({'windowsimagebackup', 'backup.mbak', 'previous versions', 'ghost images', 'windows.old'})
USER_SEGMENTS = frozenset({'my documents', 'my pictures', 'my music', 'my videos', 'documents', 'pictures', 'photos', 'desktop',
                           'music', 'videos', 'downloads', 'onedrive', 'dropbox', 'favorites', 'contacts', 'saved games'})


def _is_backup_segment(seg: str) -> bool:
    return seg in BACKUP_NAME_SEGMENTS or 'backup' in seg or 'seagate' in seg


@lru_cache(maxsize=300_000)
def context_mask_of_path(full: str) -> int:
    """Directory-derived context attributes of a folded, '/'-separated volume-relative directory path."""
    segs = tuple(s for s in full.split('/') if s) if full else ()
    first = segs[0] if segs else ''
    mask = 0
    if any(s in cc.TEMP_SEGMENTS for s in segs):
        mask |= CONTEXT_BIT['temp']
    if any(s in cc.DEV_SEGMENTS for s in segs):
        mask |= CONTEXT_BIT['devtool']
    if 'filehistory' in segs:
        mask |= CONTEXT_BIT['filehistory'] | CONTEXT_BIT['backup']
    if any(_is_backup_segment(s) for s in segs):
        mask |= CONTEXT_BIT['backup']
    if first in OS_TOP_STRICT or (first == 'windows.old' and len(segs) > 1 and segs[1] in ('windows', 'winnt')):
        mask |= CONTEXT_BIT['os']
    if any(s in APP_ANY_SEGMENTS for s in segs) or first in cc.APP_TOP:
        mask |= CONTEXT_BIT['installed_app']
    if any(s in APPDATA_SEGMENTS for s in segs):
        mask |= CONTEXT_BIT['appdata']
    in_profile = (first == 'users' and len(segs) >= 2) or (first == 'documents and settings' and len(segs) >= 2) or \
        any(s == 'users' for s in segs[1:])
    if (in_profile and not (mask & (CONTEXT_BIT['appdata'] | CONTEXT_BIT['installed_app'] | CONTEXT_BIT['os']))) \
            or (any(s in USER_SEGMENTS for s in segs) and not (mask & (CONTEXT_BIT['installed_app'] | CONTEXT_BIT['os']))):
        mask |= CONTEXT_BIT['user']
    return mask


def context_mask(full: str, ext: str = '', special: str = '') -> int:
    """Context attributes of one file: its directory's attributes plus file-level system/temporary evidence."""
    mask = context_mask_of_path(full)
    if special in OS_FILE_NAMES or (special and special.startswith('ntuser.dat')):
        mask |= CONTEXT_BIT['os']
    if special in TEMP_FILE_NAMES or ext in TEMP_EXT_STRICT:
        mask |= CONTEXT_BIT['temp']
    return mask


def primary_context(mask: int) -> str:
    for cid, bit, _ in CONTEXTS:
        if mask & bit:
            return cid
    return 'unclassified'


def context_ids(mask: int) -> tuple:
    return tuple(cid for cid, bit, _ in CONTEXTS if mask & bit) or ('unclassified',)


# ---------------------------------------------------------------------------------------------------- extension plausibility
EXT_CLASSES = (
    ('recognised', 'Recognised extension'),
    ('plausible', 'Plausible unknown extension'),
    ('unusual', 'Unusual extension string'),
    ('none', 'No extension'),
)
EXT_CLASS_NAMES = dict(EXT_CLASSES)
PLAUSIBLE_CHARS = re.compile(r'^\.[a-z0-9_~$#+@!%&-]{1,10}$')
# Content-type vocabularies plus everything DC6A already recognised.
KNOWN_EXTENSIONS = frozenset(cc.RECOGNISED_EXTENSIONS) | frozenset(_EXT_CONTENT) | TEMP_EXT_STRICT


def ext_class(ext: str) -> str:
    """Advisory descriptive class of a folded extension string (leading dot included, '' for none).

    'unusual' means the string does not look like a file-type suffix (spaces, punctuation or more than 10 characters: typically
    the tail of a sentence-like file name that contains a full stop).  It is a description only: the original extension string
    and file name are always retained and an unusual extension never causes a file to be hidden or excluded."""
    if not ext:
        return 'none'
    if ext in KNOWN_EXTENSIONS:
        return 'recognised'
    return 'plausible' if PLAUSIBLE_CHARS.match(ext) else 'unusual'
