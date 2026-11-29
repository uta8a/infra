# PLaMo Translation API 運用手順

PLaMo 3 Translate 2B Q4_K_MをCPU版llama.cppで1 replica実行する。APIはNodePort
`30800`だけでLAN `192.168.30.0/24`へ公開し、Bearer認証を必須にする。Ingress、
Cloudflare Tunnel、Tailscaleは使わない。TLS終端を提供する既存のLAN向けIngressは
現構成にないため、初期構成はHTTPである。翻訳内容はLAN上で暗号化されない点を
了承し、異なるVLANやインターネットへポートを転送しない。

## 固定した依存関係

判定日は2026-11-30（Asia/Tokyo）。公開後14日未満のrevisionは採用しない。

| 対象 | 固定値 | 公開日時 | 検証値 |
| --- | --- | --- | --- |
| PLaMo 3 Translate 2B GGUF | revision `228a27cc0bb4f111219963848d50a3127c16ca73` | 2026-11-08 14:48 JST | Q4_K_M SHA-256 `1ffd9073afcc70e35ccc942428aa2b73d7aa2b9ea779bf504b775369e0276c13` |
| llama.cpp | `b12407` / commit `e574a17b062be51b98e239ccd3d3743e3d902333` | 2026-11-15 19:04 JST | OCI index digest `sha256:89fe93c2ef53ea2d09ca9f53db8878a8f57bb6b143eb63c76a9c218fb583b392` |
| curl model downloader | `curlimages/curl:8.16.0` | 2025-09-12 17:09 JST | OCI index digest `sha256:463eaf6072688fe96ac64fa623fe73e1dbe25d8ad6c34404a669ad3ce1f104b6` |

モデルrevisionとLFS SHA-256はHugging Face API、llama.cppのrelease日時はGitHub
Releases API、image digestはGHCR Registry API、curlはDocker Hub APIで確認した。
モデルカードが指定する `--jinja --no-prefill-assistant` を使用し、埋め込み済みchat
templateからPFML3 promptを生成する。モデルはPLaMo Community Licenseであり、利用前に
用途がライセンス条件を満たすことを確認する。

## 初回デプロイ

1. mainの `home-k8s OCI artifact` workflowが成功したら、summaryにある
   `home-k8s-app` digestを `application.example.yaml` のplaceholderへ設定する。
2. `AppProject` と `Application` の差分を確認し、Argo CDで手動syncする。最初のsyncは
   Secret未作成のためPodが待機するが、`CreateNamespace=true`でnamespaceとPVCを作る。
3. 32 byte以上のランダムなAPI keyをGit外で生成し、値を表示しない方法でSecretを作る。

```bash
umask 077
PLAMO_SECRET_FILE=$(mktemp)
openssl rand -base64 32 > "$PLAMO_SECRET_FILE"
kubectl -n plamo create secret generic plamo-api \
  --from-file=api-key="$PLAMO_SECRET_FILE" \
  --dry-run=client -o yaml | kubectl apply -f -
rm -f "$PLAMO_SECRET_FILE"
kubectl -n plamo rollout status deployment/plamo --timeout=20m
```

Secret値をshell引数、Git、Argo CD artifact、ログへ含めない。キー名だけを確認する場合は
`kubectl -n plamo get secret plamo-api -o jsonpath='{.data}' | jq 'keys'` を使う。
初回init containerは約1.81 GBを取得してSHA-256を照合する。以後はLonghorn PVC上の
チェックサムが一致すればdownloadを省略する。不一致・中断時の一時ファイルは再取得する。

## LANとDNS

UniFiの内部DNSで `plamo.home.arpa` を、PLaMo Podを固定配置するgreenノードの固定IP
`192.168.30.62` に向ける。クライアントは `http://plamo.home.arpa:30800/v1` を使う。
NodePortは `externalTrafficPolicy: Local` で送信元IPを保持し、NetworkPolicyがLANの
CIDRを評価できるようにする。1 replicaとRWO PVCのため、green停止中はAPIも停止する。
WAN port forwarding、Cloudflare public hostname、Tailscale Ingressは作らない。

VLAN間ポリシーは既存のUniFi設定を変更せず、利用を許可するLANだけから
`192.168.30.62:30800/TCP`へ到達できることを確認する。Kubernetes NetworkPolicyも
`192.168.30.0/24`以外を許可しないが、Service経由のsource NATの挙動はCNIに依存するため、
外周ファイアウォールの代替とは扱わない。

## 利用方法

```dotenv
PLAMO_API_KEY=<plamo-api Secretと同じ値>
PLAMO_BASE_URL=http://plamo.home.arpa:30800/v1
TRANSLATION_MODEL=plamo-3-translate
```

```bash
curl --fail-with-body "$PLAMO_BASE_URL/models" \
  -H "Authorization: Bearer $PLAMO_API_KEY"

curl --fail-with-body "$PLAMO_BASE_URL/chat/completions" \
  -H "Authorization: Bearer $PLAMO_API_KEY" \
  -H 'Content-Type: application/json' \
  --data-binary @- <<'JSON'
{"model":"plamo-3-translate","messages":[{"role":"user","content":"The release completed successfully."}],"chat_template_kwargs":{"source_lang":"en","target_lang":"ja"},"temperature":0,"max_tokens":512,"stop":["<|plamo:tag|>","<|plamo:bos|>"]}
JSON
```

OpenAI Python SDKではPLaMo固有の翻訳方向を `extra_body` で渡す。

```python
import os
from openai import OpenAI

client = OpenAI(base_url=os.environ["PLAMO_BASE_URL"], api_key=os.environ["PLAMO_API_KEY"])
response = client.chat.completions.create(
    model=os.environ["TRANSLATION_MODEL"],
    messages=[{"role": "user", "content": "The release completed successfully."}],
    temperature=0,
    max_tokens=512,
    stop=["<|plamo:tag|>", "<|plamo:bos|>"],
    extra_body={"chat_template_kwargs": {"source_lang": "en", "target_lang": "ja"}},
)
print(response.choices[0].message.content)
```

chat completionsの形式はOpenAI互換だが、翻訳方向、文体、用語集などのprompt契約は
PLaMo固有である。日英・英日は方向を自動判定できるが、再現性のため `source_lang` と
`target_lang` を明示する。長文は入力と出力の合計をこのデプロイの8,192 token以内にする。

## 検証とベンチマーク

管理端末で環境変数を設定して実行する。

```bash
python3 home-k8s-app/plamo/smoke-test.py
python3 home-k8s-app/plamo/benchmark.py | tee plamo-benchmark.json
curl --fail-with-body http://plamo.home.arpa:30800/metrics \
  -H "Authorization: Bearer $PLAMO_API_KEY"
kubectl -n plamo top pod -l app.kubernetes.io/name=plamo --containers
kubectl -n plamo get pod -l app.kubernetes.io/name=plamo \
  -o custom-columns=NAME:.metadata.name,RESTARTS:.status.containerStatuses[0].restartCount
```

benchmarkは短文、数段落、技術記事相当、日英を逐次実行し、end-to-end latency、token数、
生成tokens/s、finish reason、出力欠落をJSONに残す。実行中に `kubectl top` を数秒間隔で
別途採取し、CPUとmemoryの最大値を同じ計測記録へ添付する。llama.cpp `/metrics` では
request数、処理中request、prompt/generation token、各throughputと時間を取得できる。
既存Prometheusはないため、この目的だけのOperatorやServiceMonitorは追加しない。
翻訳本文を通常ログへ出さないためserver logは無効化し、稼働状況はprobe、Kubernetes event、
API responseとmetricsで確認する。

## 更新、キー交換、ロールバック

- モデルは新revisionの公開から14日経過後に、revision、対象ファイルのLFS SHA-256、
  公開日時、licenseとchat template差分をレビューして同時に更新する。PVC内の旧ファイルは
  init containerがチェックサム不一致を検出して安全に置換する。
- llama.cppとcurl imageも公開から14日経過後にrelease notes、digest、PLaMo smoke testを
  確認する。mutable tagはmanifestへ書かない。
- API key交換は新しいSecretをapplyして `kubectl -n plamo rollout restart deployment/plamo`
  を行い、旧key拒否と新key成功を確認する。通常ログにrequest bodyやAuthorizationを出さない。
- マニフェストのロールバックはApplicationの `targetRevision` を直前のOCI digestへ戻し、
  Argo CD diff後に手動syncする。PVCは削除しない。モデルrevision自体を戻す場合は旧checksumと
  URLを含む旧artifactへ戻すとinit containerが検証して置換する。

実クラスタへのsync、翻訳品質、速度、CPU・memory実測、DNSとVLAN到達制御は
マニフェストの静的検証だけでは完了しない。適用後に上記手順で記録する。
