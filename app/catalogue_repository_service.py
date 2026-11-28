"""DC6C helper-service operations for the consolidation repository (mixed into catalogue_browse_service.Engine).

Operations are named repo_* (plus build_info) and travel the same private session protocol as every other helper operation (hex-encoded
UTF-8 lines).  The helper holds ONE open repository.  The repository location the owner last used is remembered beside the catalogue
registry (an absolute path on THIS computer only - the repository itself stores no absolute path).  No historical drive is accessed and
no catalogue, index or project file is modified: associating a project only reads them and writes repository rows.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import catalogue_build as build
import catalogue_repository as rp
import catalogue_repository_project as rproj
import catalogue_selection as sel

T = chr(9)
SETTINGS = 'repository-location.json'


def _hx(text) -> str:
    return str(text).encode('utf-8', 'surrogatepass').hex().upper()


def human(n) -> str:
    n = float(n)
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB'):
        if n < 1024 or unit == 'TiB':
            return f'{int(n)} B' if unit == 'B' else f'{n:.2f} {unit}'
        n /= 1024
    return ''


def exact(n) -> str:
    return f'{human(n)} ({int(n):,} bytes)'


def info_lines(s: dict) -> list:
    """The repository facts, in the order the owner reads them.  Metadata-based candidates and verified relationships are never mixed."""
    st = s['content_by_status']
    odd = ', '.join(f'{k}: {v}' for k, v in sorted(st.items()) if k != 'preserved')
    lines = [
        f'Repository: {s["name"]}',
        f'Location: {s["location"]}',
        f'Repository identity: {s["repository_id"]}',
        f'Repository schema version: {s["schema_version"]} (this program supports up to {rp.REPOSITORY_SCHEMA})',
        f'Created (UTC): {s["created_utc"]}',
        f'Destination capacity: {exact(s["free_bytes"])} free of {exact(s["total_bytes"])}',
        f'Verified preserved content: {s["content_count"]:,} item(s), {exact(s["content_bytes"])} physical bytes',
        f'Historical occurrences: {s["occurrence_count"]:,} from {s["source_count"]:,} catalogue snapshot(s) (never discarded because of duplication)',
        f'Selected occurrences (include decision in at least one project): {s["selected_occurrences"]:,}',
        f'Content still requiring acquisition: {s["occurrences_pending"]:,} occurrence(s), about {exact(s["pending_bytes"])} by catalogue sizes'
        + (f' ({s["pending_unknown_size"]:,} without a recorded size)' if s['pending_unknown_size'] else ''),
        f'Verified duplicate relationships: {s["verified_duplicate_links"]:,} occurrence(s) share content already stored once (SHA-256 verified), saving {exact(s["verified_duplicate_bytes"])}',
        f'Potential duplicate content (metadata only, NOT verified): {s["candidate_groups"]:,} group(s) of not-yet-acquired occurrences with the same name, size and time; '
        f'{s["candidate_surplus"]:,} extra occurrence(s), about {exact(s["candidate_surplus_bytes"])}',
        f'Acquisition: preserved {s["occurrences_preserved"]:,}, needs acquisition {s["occurrences_pending"] - s["occurrences_failed"]:,}, failed {s["occurrences_failed"]:,}',
        f'Verification: {s["content_count"]:,} item(s) verified by SHA-256 when preserved' + (f'; other statuses - {odd}' if odd else '; no other status recorded'),
        f'Interrupted operations awaiting reconciliation: {s["incomplete_operations"]}',
    ]
    return lines


def project_line(p: dict) -> str:
    return (f'{p["name"]} - {p["acceptance"] or "draft"}; selected {p["include"]:,} (preserved {p["selected_preserved"]:,}, needs acquisition {p["selected_pending"]:,}, '
            f'about {human(p["selected_pending_bytes"])}); review {p["review"]:,}; excluded {p["exclude"]:,}; withdrawn {p["withdrawn"]:,}; last associated {p["refreshed_utc"]}')


class RepoOps:
    repo = None

    # -- helpers ---------------------------------------------------------------------------------------------------------------
    def _repo_settings_path(self) -> Path:
        return self._sync_registry_dir() / SETTINGS

    def _repo_remember(self, location):
        try:
            self._repo_settings_path().write_text(json.dumps({'version': 1, 'location': str(location)}), encoding='utf-8')
        except OSError:
            pass

    def _repo_remembered(self) -> str:
        try:
            return json.loads(self._repo_settings_path().read_text(encoding='utf-8')).get('location', '')
        except (OSError, ValueError):
            return ''

    def _repo_close(self):
        if self.repo is not None:
            self.repo.close()
            self.repo = None

    def _repo_source_roots(self):
        roots = []
        for e in self._registry_entries():
            mount = str(e.get('old_mount', '') or '')
            if mount:
                roots.append(str(Path(mount) / str(e.get('relative_root', '') or '')))
        return roots

    def _repo_reply(self, message='', extra=()):
        lines = ['OK', 'S' + T + 'message' + T + _hx(message), 'S' + T + 'build' + T + _hx(build.identity()['build_id'])]
        saved = [name for name, _, _ in sel.list_projects(self._cons_dir())]
        lines.append('S' + T + 'saved_projects' + T + _hx('\n'.join(saved)))
        lines.append('S' + T + 'open_project' + T + _hx(self.cons_project.name if self.cons_project is not None else ''))
        lines.append('S' + T + 'remembered' + T + _hx(self._repo_remembered()))
        if self.repo is None:
            lines.append('N' + T + 'open' + T + '0')
        else:
            s = self._repo_stats()
            lines.append('N' + T + 'open' + T + '1')
            lines.append('S' + T + 'location' + T + _hx(s['location']))
            for k in ('content_count', 'content_bytes', 'occurrence_count', 'occurrences_pending', 'occurrences_preserved', 'selected_occurrences', 'free_bytes',
                      'verified_duplicate_links', 'candidate_groups', 'source_count', 'schema_version', 'incomplete_operations'):
                lines.append('N' + T + k + T + str(int(s[k])))
            for text in info_lines(s):
                lines.append('U' + T + _hx(text))
            for p in s['projects']:
                lines.append('Q' + T + _hx(p['name']) + T + _hx(project_line(p)))
        return lines + list(extra)

    # -- operations ------------------------------------------------------------------------------------------------------------
    def op_build_info(self, a):
        i = build.identity()
        lines = ['OK']
        for k in ('version', 'build_id', 'commit', 'commit_short', 'branch', 'fingerprint_short', 'source', 'built_utc'):
            lines.append('S' + T + k + T + _hx(i[k]))
        lines.append('S' + T + 'modified' + T + _hx('1' if i['modified'] else '0'))
        lines.append('S' + T + 'text' + T + _hx('\n'.join(build.describe(i))))
        return lines

    def op_repo_state(self, a):
        """The open repository, or the last remembered one (opened if it is still there)."""
        if self.repo is None:
            where = self._repo_remembered()
            if where and (Path(where) / rp.MARKER_NAME).is_file():
                try:
                    self.repo = rp.Repository.open(where)
                except rp.RepositoryError as exc:
                    return self._repo_reply(f'The remembered repository could not be opened: {exc}')
        return self._repo_reply('Repository ready.' if self.repo is not None else 'No repository is open. Create a new repository or open an existing one.')

    def op_repo_create(self, a):
        location = a.get('location', '').strip().strip('"')
        if not location:
            raise rp.RepositoryError('Choose or type the folder for the new repository.')
        repo = rp.Repository.create(location, a.get('name', '').strip(), source_roots=self._repo_source_roots(), allow_inside_source=a.get('allow', '0') == '1')
        self._repo_close()
        self.repo = repo
        self._repo_remember(repo.root)
        return self._repo_reply(f'Repository created at {repo.root}. Nothing has been copied yet.')

    def op_repo_open(self, a):
        location = a.get('location', '').strip().strip('"')
        if not location:
            raise rp.RepositoryError('Choose or type the folder of the repository to open.')
        repo = rp.Repository.open(location)
        self._repo_close()
        self.repo = repo
        self._repo_remember(repo.root)
        return self._repo_reply(f'Repository opened: {repo.name}.')

    def op_repo_explorer(self, a):
        if self.repo is None:
            raise rp.RepositoryError('No repository is open.')
        os.startfile(str(self.repo.root))          # Windows Explorer; the folder holds ordinary files
        return self._repo_reply(f'Opened {self.repo.root} in Windows Explorer.')

    def op_repo_associate(self, a):
        """Associate a saved consolidation project with the open repository.  Reads the project and its catalogues' indexes only."""
        self.cancel.clear()
        if self.repo is None:
            raise rp.RepositoryError('Open or create a repository first.')
        name = a.get('project', '').strip()
        if not name:
            raise rp.RepositoryError('Choose the consolidation project to associate.')
        own = False
        project = self.cons_project if (self.cons_project is not None and self.cons_project.name == name) else None
        if project is None:
            path = next((p for n, p, _ in sel.list_projects(self._cons_dir()) if n == name), None)
            if path is None:
                raise rp.RepositoryError(f'No saved project named "{name}".')
            project = sel.Project(path)
            own = True
        try:
            dbs = [s[1] for s in project.sources() if s[12]]
            if not dbs:
                raise rp.RepositoryError('The project has no participating catalogue.')
            members, errors = self._cons_members(dbs)
            summary = rproj.associate_project(self.repo, project, members, progress=lambda t: (self.watch_cancel(), self.progress(t)), cancel=self.cancel)
        finally:
            if own:
                project.close()
        text = (f'Project "{summary["project"]}" associated: {summary["memberships"]:,} selected occurrence(s) recorded '
                f'({summary["occurrences_new"]:,} new, {summary["occurrences_existing"]:,} already known); {summary["withdrawn"]:,} withdrawn. '
                'No drive was read and nothing was copied: every selected occurrence now needs acquisition.')
        if summary['unavailable']:
            text += ' NOT ASSOCIATED (catalogue unavailable): ' + ', '.join(summary['unavailable']) + '.'
        return self._repo_reply(text)
