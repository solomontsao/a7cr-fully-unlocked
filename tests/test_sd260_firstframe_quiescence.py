"""Text-only review of the C branches and a separate desktop order model.

No runtime import or execution of the original sources or build helpers.
The standalone C test uses only synthetic, local fields.
"""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SRC = HERE.parent/"tools/native_recipe"


def text(name):
    return (SRC/name).read_text(encoding="utf-8")


def compact(source):
    return re.sub(r"\s+", "", re.sub(r"/\*.*?\*/", "", source, flags=re.S))


def function(file, name):
    """Extract one local definition by balanced braces, without building it."""
    source = re.sub(r"/\*.*?\*/", "", text(file), flags=re.S)
    defs = list(re.finditer(r"\b"+re.escape(name)+r"\s*\([^(){}]*\)\s*\{", source))
    if len(defs) != 1:
        raise ValueError("Expected one "+name+" definition")
    start = defs[0].end()
    depth = 1
    for index in range(start, len(source)):
        depth += int(source[index]=="{") - int(source[index]=="}")
        if not depth:
            return source[start:index]
    raise ValueError("Unterminated function "+name)


class QuiescenceReview(unittest.TestCase):
    def test_lifecycle_fields_are_distinct(self):
        source = re.sub(r"/\*.*?\*/", "", text("cp_lifecycle.c"), flags=re.S)
        body = re.search(r"struct lifecycle\s*\{([^}]+)\}", source)[1]
        fields = []
        for statement in body.strip().split(";"):
            if not statement.strip():
                continue
            u32, names = statement.strip().split(None, 1)
            self.assertEqual(u32, "u32")
            for raw in names.split(","):
                name, n = re.fullmatch(r"(\w+)(?:\[(\d+)\])?", raw.strip()).groups()
                fields.extend([name]*int(n or 1))
        self.assertEqual(len(fields), 32)
        self.assertEqual([fields[i] for i in (2, 16, 18, 22, 24, 28, 31)],
                         ["epoch", "lock", "source_lease", "source_phase", "source_epoch",
                          "recovery_queued_epoch", "source_collected"])

    def test_ordinary_early_returns_and_cleanup(self):
        body = function("cp_lifecycle.c", "nl_source_quiescent")
        self.assertEqual(len(re.findall(r"\breturn\b", body)), 2)
        part = compact(body).split("if(!epoch||!enter(&irq))return0;")
        self.assertEqual(len(part), 2)
        after = part[1]
        self.assertEqual(after.count("goto"), after.count("gotodone;"))
        self.assertEqual(after.count("leave("), 1)
        self.assertNotIn("enter(", after)
        self.assertNotIn("S->lock", after)
        self.assertNotIn("pending(", after)
        self.assertIn("||load(pub+3)||", after)
        self.assertTrue(after.endswith(
            "result=native_idle();if(result&&S->recovery_queued_epoch==epoch)"
            "S->source_collected|=4;done:leave(irq);returnresult;"))
        self.assertEqual(compact(function("cp_lifecycle.c", "native_idle")),
                         "for(u32i=0;i<13;++i)if(load(BUSY+i))return0;return1;")
        self.assertTrue(compact(function("cp_lifecycle.c", "leave")).startswith(
            "__atomic_store_n(&S->lock,0,__ATOMIC_RELEASE);"))

    def test_pending_has_a_distinct_return_and_leave(self):
        body = function("cp_route1.c", "n1_pending")
        self.assertEqual(len(re.findall(r"\breturn\b", body)), 2)
        self.assertEqual(body.count("NL_ENTER"), 1)
        normal = compact(body).split("if(!epoch||!CALL1(NL_ENTER,(u32)&irq))return0;")
        self.assertEqual(len(normal), 2)
        self.assertTrue(normal[1].endswith("returnn1_pending_return(irq,result);"))
        self.assertIn("(L[31]&4)", normal[1])
        self.assertIn("P[3]==epoch", normal[1])
        tail = compact(function("cp_route1.c", "n1_pending_return"))
        self.assertEqual(tail, "if(result)for(u32i=0;i<13;++i)if(B[i]){result=0;break;}"
                         "CALL1(NL_LEAVE,irq);returnresult;")
        wrappers = compact(text("cp_route1.py"))
        self.assertIn("NL_ENTER=lifecycle.entries['nl_timer_enter']", wrappers)
        self.assertIn("NL_LEAVE=lifecycle.entries['nl_timer_leave']", wrappers)
        self.assertEqual(compact(function("cp_lifecycle.c","nl_timer_enter")), "returnenter(saved);")
        self.assertEqual(compact(function("cp_lifecycle.c","nl_timer_leave")), "leave(saved);")

    def test_recovery_order_and_route_one_short_circuit(self):
        file = "cp_workers_recovery.c"
        self.assertEqual(compact(function("cp_workers_schedule.c","ns_recovery_quiescent")),
                         "returnCALL1(NL_QUIESCENT,epoch);")
        self.assertIn("source_adapter.entries['ns_recovery_quiescent']",
                      compact(text("cp_workers_recovery.py")))
        self.assertIn("lifecycle.entries['nl_source_quiescent']", compact(text("cp_workers_schedule.py")))
        self.assertEqual(compact(function(file,"quiescent")), "returnCALL1(NS_QUIESCENT,epoch);")
        self.assertEqual(compact(function(file,"ready")), "returnCALL2(NC_READY,epoch,0);")
        composed = compact(text("cp_route1.py"))
        self.assertIn("returnCALL1(NS_QUIESCENT,epoch)||pending(epoch);", composed)
        self.assertIn("returnpending(epoch)||CALL2(NC_READY,epoch,0);", composed)
        for name in ("nq_restart", "nq_collect", "nq_pump"):
            body = compact(function(file,name))
            self.assertLess(body.index("quiescent(epoch)"), body.index("ready(epoch)"))
            self.assertNotIn("LIFE+16", body)
        pump = compact(function(file,"nq_pump"))
        self.assertLess(pump.index("quiescent(epoch)"), pump.index("LIFE+28"))
        self.assertLess(pump.index("LIFE+28"), pump.index("ready(epoch)"))
        self.assertIn("LIFE+28,&epoch,0", compact(function(file,"done")))

    def test_regular_entry_has_no_deadline_on_a_still_owned_lock(self):
        body = compact(text("cp_lifecycle.c"))
        self.assertIn("enter(u32*saved){returnenter_limit(saved,0);}", body)
        self.assertIn("if(old>1||(budget&&!--budget))", body)
        self.assertIn("if(old!=1)", body)

    def test_portable_model_matrix(self):
        cc = shutil.which("cc")
        if not cc:
            self.skipTest("Needs a host C11 compiler")
        with tempfile.TemporaryDirectory(prefix="order-") as tmp:
            for opt in ("-O0","-O2","-Os"):
                out = Path(tmp)/"model"
                subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", opt,
                                str(HERE/"sd260_firstframe_quiescence.c"), "-o", str(out)],
                               check=True)
                report = subprocess.check_output([str(out)], text=True, timeout=15).strip()
                self.assertEqual(report, "matrix=49392 regular_pairs=2 waiting_pairs=3 foreign_busy=2")


if __name__ == "__main__":
    unittest.main()
