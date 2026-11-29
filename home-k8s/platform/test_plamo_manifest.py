"""PLaMo workloadの固定依存、認証、LAN公開境界を守る構成テスト。"""
from pathlib import Path
import unittest


REPOSITORY = Path(__file__).resolve().parents[2]
MANIFEST = REPOSITORY / "home-k8s-app/plamo/manifest.yaml"
APPLICATION = REPOSITORY / "home-k8s-app/plamo/application.example.yaml"


class PlamoManifestTest(unittest.TestCase):
    def test_dependencies_and_model_are_immutable(self):
        manifest = MANIFEST.read_text()
        self.assertNotIn(":latest", manifest)
        self.assertIn("llama.cpp@sha256:89fe93c2ef53ea2d09ca9f53db8878a8f57bb6b143eb63c76a9c218fb583b392", manifest)
        self.assertIn("curl@sha256:463eaf6072688fe96ac64fa623fe73e1dbe25d8ad6c34404a669ad3ce1f104b6", manifest)
        self.assertIn("228a27cc0bb4f111219963848d50a3127c16ca73", manifest)
        self.assertIn("1ffd9073afcc70e35ccc942428aa2b73d7aa2b9ea779bf504b775369e0276c13", manifest)

    def test_api_is_authenticated_and_lan_limited(self):
        manifest = MANIFEST.read_text()
        self.assertIn("--api-key-file", manifest)
        self.assertIn("--log-disable", manifest)
        self.assertIn("secretName: plamo-api", manifest)
        self.assertIn("cidr: 192.168.30.0/24", manifest)
        self.assertIn("nodePort: 30800", manifest)
        self.assertIn("externalTrafficPolicy: Local", manifest)
        self.assertIn("kubernetes.io/hostname: home-k8s-prod-green", manifest)
        self.assertNotIn("kind: Ingress", manifest)
        self.assertNotIn("type: LoadBalancer", manifest)

    def test_argocd_scope_is_namespaced(self):
        application = APPLICATION.read_text()
        self.assertIn('{group: "", kind: Namespace}', application)
        self.assertIn("namespace: plamo", application)
        self.assertIn("syncOptions: [CreateNamespace=true]", application)


if __name__ == "__main__":
    unittest.main()
