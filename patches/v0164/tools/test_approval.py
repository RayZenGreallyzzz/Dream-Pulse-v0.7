"""Synthetic tests of the independent approval gate. No private audio."""
import csv, tempfile, unittest
from pathlib import Path
import numpy as np
from prepare_data import FIELDS, RATE, export_approved, wav_bytes, sha

VOICE = 'dream_ref_hello'

class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.review = self.root / 'review'
        self.output = self.root / 'approved'
        self.rows = []
        for i, part in enumerate(('train','holdout')):
            rel = f'{VOICE}/{part}/000.wav'
            clip = self.review / rel
            clip.parent.mkdir(parents=True)
            pcm = (3000*np.sin(2*np.pi*(170+i*30)*np.arange(3*RATE)/RATE)).astype(np.int16)
            blob = wav_bytes(pcm)
            clip.write_bytes(blob)
            self.rows.append(dict(voice_id=VOICE, clip=rel, split=part,
                                  sha256=sha(blob), approved='yes'))
        self.write_rows()
    def write_rows(self):
        with (self.review/'review.csv').open('w', newline='', encoding='utf-8-sig') as f:
            writer=csv.DictWriter(f,fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(self.rows)
    def test_one_voice_exports_without_other_three(self):
        manifest=export_approved(self.review,self.output,2,VOICE)
        self.assertEqual(set(manifest['training_seconds']),{VOICE})
        self.assertEqual(len(manifest['files']),2)
        self.assertFalse(manifest['training_performed'])
        self.assertTrue((self.output/VOICE/'train/000.wav').is_file())
    def test_all_voice_gate_still_enforced(self):
        with self.assertRaisesRegex(ValueError,'Insufficient approved audio'):
            export_approved(self.review,self.output,2)
        self.assertFalse(self.output.exists())
    def test_unapproved_clip_does_not_enter_training(self):
        self.rows[0]['approved']='no'
        self.write_rows()
        with self.assertRaisesRegex(ValueError,'Insufficient approved audio'):
            export_approved(self.review,self.output,2,VOICE)
    def test_modified_recording_rejected(self):
        (self.review/self.rows[0]['clip']).write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError,'checksum'):
            export_approved(self.review,self.output,2,VOICE)
    def test_duplicate_content_across_holdout_rejected(self):
        source=self.review/self.rows[0]['clip']
        target=self.review/self.rows[1]['clip']
        target.write_bytes(source.read_bytes())
        self.rows[1]['sha256']=self.rows[0]['sha256']
        self.write_rows()
        with self.assertRaisesRegex(ValueError,'Duplicate audio'):
            export_approved(self.review,self.output,2,VOICE)

if __name__=='__main__':
    unittest.main()
