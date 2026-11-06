import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import build_release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        self.schemas = self.root / 'pf-schemas'
        self.schemas.mkdir()
        # Native schema compatibility is checked separately with the actual PF
        # schemas. These unit tests isolate publication/hash behavior.
        (self.schemas / 'normalized-update-manifest.schema.json').write_text('{"type":"object"}', encoding='utf-8')
        self.bundle = dict(id='processforge.official.joomla-content-management', version='1.0.0',
            released_at='2026-11-06T07:35:00Z', required_knowledge_packages=[
                dict(id='joomla.rest-api.common', constraint='>=1.1.0 <2.0.0')])
        for directory in build_release.PUBLIC_DIRECTORIES:
            (self.source / directory).mkdir()
        for name in build_release.PUBLIC_ROOT_FILES:
            (self.source / name).write_text('public source\n', encoding='utf-8')
        (self.source / 'bundle.json').write_text(json.dumps(self.bundle), encoding='utf-8')
        self.patches = [patch.object(build_release, 'ROOT', self.source),
                        patch.object(build_release, 'check', return_value=dict(status='passed', version='1.0.0'))]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def test_published_pointer_matches_actual_zip_and_checksum(self):
        out = self.root / 'release'
        result = build_release.build(out, self.schemas)
        archive = out / result['archive']
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        feed = json.loads((self.source / build_release.UPDATE_MANIFEST).read_text(encoding='utf-8'))
        subject = feed['subjects'][0]
        artifact = subject['versions'][0]['artifacts'][0]
        self.assertEqual((subject['type'], subject['id']), ('process_package', self.bundle['id']))
        self.assertEqual(artifact['sha256'], digest)
        self.assertEqual(artifact['size'], archive.stat().st_size)
        self.assertTrue(artifact['url'].endswith('/v1.0.0/' + archive.name))
        self.assertEqual((out / 'SHA256SUMS').read_text().split()[0], digest)
        with zipfile.ZipFile(archive) as z:
            self.assertIn('package.yaml', z.namelist())
            self.assertNotIn(build_release.UPDATE_MANIFEST, z.namelist())

    def test_changed_published_version_is_rejected_without_replacing_files(self):
        out = self.root / 'release'
        result = build_release.build(out, self.schemas)
        pointer = self.source / build_release.UPDATE_MANIFEST
        before, payload = pointer.read_bytes(), (out / result['archive']).read_bytes()
        (self.source / 'README.md').write_text('changed source\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Version artifact changed'):
            build_release.build(out, self.schemas)
        self.assertEqual(pointer.read_bytes(), before)
        self.assertEqual((out / result['archive']).read_bytes(), payload)

    def test_validation_build_keeps_published_pointer(self):
        build_release.build(self.root / 'release', self.schemas)
        pointer = self.source / build_release.UPDATE_MANIFEST
        before = pointer.read_bytes()
        (self.source / 'README.md').write_text('CI variant\n', encoding='utf-8')
        result = build_release.build(self.root / 'validation', self.schemas, validation_build=True)
        self.assertFalse(result['public_pointer_written'])
        self.assertEqual(pointer.read_bytes(), before)
        self.assertTrue((self.root / 'validation/joomla-content-management.json').is_file())

    def test_new_version_preserves_release_history(self):
        artifact = self.root / 'payload.zip'
        artifact.write_bytes(b'payload')
        previous = dict(subjects=[dict(id=self.bundle['id'], type='process_package', versions=[
            dict(version='0.9.0', artifacts=[dict(sha256='a' * 64)])])])
        original = copy.deepcopy(previous)
        feed = build_release.release_manifest(self.bundle, artifact, 'b' * 64, previous)
        self.assertEqual(previous, original)
        self.assertEqual(feed['subjects'][0]['versions'][0], previous['subjects'][0]['versions'][0])
        self.assertEqual(feed['channels']['stable']['latest'], '1.0.0')


if __name__ == '__main__':
    unittest.main()
