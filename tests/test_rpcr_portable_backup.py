import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from backend.backend import DataManager
from backend.estrategia_rpcr import PoliticaRPCR, avaliar_rpcr
from backend.recovery_bundle import digest, exportar_pacote, recuperar_pacote
from backend.rpcr_estado import EstadoRPCR


class RPCRPortableBackupTests(unittest.TestCase):
    def test_restores_local_config_and_audit_and_rejects_modified_audit(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "data"
            dm = DataManager(data_dir=source, auto_import_legacy=False)
            state = EstadoRPCR(source)
            policy = PoliticaRPCR()
            state.salvar(policy, "Bear")
            inputs = dict(btc="1", caixa="500", preco="500", medio="600")
            decision = avaliar_rpcr(policy, "Bear", **inputs)
            state.registrar(1, inputs, decision)
            state.registrar(1, inputs, decision, evento="reconhecimento")
            files = (state.arquivo, state.ultima, state.auditoria)
            expected = {file.name: file.read_bytes() for file in files}
            (source / "estrategia-nao-reconhecida.json").write_text("{}")

            bundle = root / "portable.zip"
            exportar_pacote(dm.arquivo_db, bundle)
            with ZipFile(bundle) as archive:
                self.assertEqual(
                    set(archive.namelist()),
                    {"manifest.json", "portfolio.sqlite3", *expected},
                )
                manifest = json.loads(archive.read("manifest.json"))
                for name, content in expected.items():
                    self.assertEqual(manifest["arquivos"][name], digest(content))
                modified = root / "modified.zip"
                with ZipFile(modified, "w") as output:
                    for name in archive.namelist():
                        content = archive.read(name)
                        if name == state.auditoria.name:
                            content += b"{}\n"
                        output.writestr(name, content)

            for file in files:
                file.unlink()
            destination = root / "restored"
            with self.assertRaisesRegex(RuntimeError, "Hash divergente"):
                recuperar_pacote(modified, destination)
            self.assertFalse(destination.exists())

            recuperar_pacote(bundle, destination)
            for name, content in expected.items():
                self.assertEqual((destination / name).read_bytes(), content)
            restored = EstadoRPCR(destination)
            self.assertEqual((restored.politica, restored.regime), (policy, "Bear"))
            self.assertEqual(len(restored.auditoria.read_text(encoding="utf-8").splitlines()), 2)
            self.assertFalse(any(file.exists() for file in files))
