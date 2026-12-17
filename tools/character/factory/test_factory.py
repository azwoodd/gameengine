"""Small controller tests against disposable receipts. No Blender process required."""
import tempfile
import unittest
from unittest.mock import patch
import factory
from recipes import core,plan,Path


class QueueTests(unittest.TestCase):
    def test_plans(self):
        for mode in ("Characters","Clothes"):
            def keys(sex):
                return {core.destination(".",j) for j in plan(sex,mode)}
            self.assertEqual(keys("Both"),keys("Male") | keys("Female"))
            self.assertEqual(len(keys("Both")),len(plan("Both",mode)))
            self.assertTrue(all("shared" in p.parts for p in keys("Male") & keys("Female")))

    def test_stop_resume_and_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            jobs=[dict(category="sample",body="male",id=name,required_files=["validation.json"])
                  for name in ("one","two")]
            calls=[]
            def simulate(*args,**kwargs):
                job,=core.read_json(root/"pending.json")
                calls.append(job["id"])
                folder=core.destination(root,job)
                core.write_json(folder/"validation.json",{"passed":True})
                core.seal(folder,job)
                if len(calls)==1:
                    (root/"stop").touch()
                return type("Result",(),{"returncode":0})
            with patch.multiple(factory,root=root,stop=root/"stop",log=root/"test.log",
                                plan=lambda *_:jobs),patch("factory.subprocess.run",simulate),patch("publish.signature",return_value=None):
                run=lambda: factory.run("Male","Characters",lambda _:None)
                self.assertIn("Stopped",run())
                self.assertEqual(calls,["one"])
                run()
                run()
                self.assertEqual(calls,["one","two"])
                (core.destination(root,jobs[0])/"validation.json").write_text("{}")
                run()
                self.assertEqual(calls,["one","two","one"])


if __name__=="__main__":
    unittest.main()
