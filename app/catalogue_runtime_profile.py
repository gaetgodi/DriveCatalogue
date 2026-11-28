"""Isolate application J processes from personal startup scripts."""
from pathlib import Path


def isolated_command(jbin, executable, script, session):
    jbin, script, session = Path(jbin), Path(script), Path(session)
    boot = (jbin.parent/'system/util/boot.ijs').read_text(encoding='utf-8')
    startup = "f=. jpath '~config/startup.ijs'"
    if startup not in boot:
        raise RuntimeError('Unsupported J boot profile: startup hook not found')
    (session/'worker-boot.ijs').write_text(boot.replace(startup, "f=. ''"), encoding='utf-8')
    profile = (jbin/'profile.ijs').read_text(encoding='utf-8')
    hook = "0!:0 <jpathsep system_:,'/util/boot.ijs'"
    if hook not in profile:
        raise RuntimeError('Unsupported installed J profile: boot hook not found')
    bootpath = str(session/'worker-boot.ijs').replace('\\', '/').replace("'", "''")
    (session/'runtime-profile.ijs').write_text(profile.replace(hook, f"0!:0 <'{bootpath}'"), encoding='utf-8')
    sentence = 'load a.{~' + ' '.join(str(b) for b in str(script).replace('\\', '/').encode('utf-8'))
    return [str(jbin/executable), '-jprofile', str(Path(__file__).with_suffix('.ijs')), '-js', sentence]
