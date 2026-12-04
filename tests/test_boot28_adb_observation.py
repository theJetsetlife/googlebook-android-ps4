"""Exercise the actual probe command with ADB's remote argument joining."""
import ast
from pathlib import Path
import subprocess
import unittest


class RemoteShellTest(unittest.TestCase):
    def test_boot_properties_survive_remote_shell_parsing(self):
        source = Path(__file__).resolve().parents[1] / "scripts/run-boot28-qemu-probe.py"
        tree = ast.parse(source.read_text())
        assignment = next(node for node in ast.walk(tree)
                          if isinstance(node, ast.Assign)
                          and any(isinstance(t, ast.Name) and t.id == "props" for t in node.targets))
        args = [ast.literal_eval(arg) for arg in assignment.value.args]
        self.assertEqual(args[0], "shell")
        fixture = '''getprop() {
case "$1" in
sys.boot_completed) printf '1';;
ro.build.type) printf 'userdebug';;
ro.debuggable) printf '1';;
init.svc.zygote|init.svc.surfaceflinger) printf 'running';;
esac
}
getenforce() { printf 'Permissive'; }
'''
        result = subprocess.run(["sh", "-c", fixture + " ".join(args[1:])],
                                text=True, capture_output=True, check=True)
        self.assertEqual(result.stdout.splitlines(),
                         ["1", "userdebug", "1", "Permissive", "running", "running"])


if __name__ == "__main__":
    unittest.main()
