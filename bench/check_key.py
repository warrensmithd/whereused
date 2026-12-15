"""One tiny API call, to check the key and the connection before a benchmark run.

    python bench/check_key.py
"""
import os
import sys

key = os.getenv("ANTHROPIC_API_KEY", "")
print(f"WHEREUSED_PROVIDER={os.getenv('WHEREUSED_PROVIDER')!r}, key set: {bool(key)}, starts sk-ant-: {key.startswith('sk-ant-')}")
for v in ("ANTHROPIC_BASE_URL", "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "https_proxy", "http_proxy"):
    if os.getenv(v):
        print(f"{v} is set to {os.getenv(v)!r}; this can cause connection errors")
try:
    import anthropic
    print(f"anthropic SDK {anthropic.__version__}")
    msg = anthropic.Anthropic().messages.create(model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"), max_tokens=10,
                                                messages=[{"role": "user", "content": "Say OK."}])
    print("API call worked:", msg.content[0].text)
except Exception as e:
    print("API call failed:", repr(e))
    c = e.__cause__ or e.__context__
    while c:
        print("  caused by:", repr(c))
        c = c.__cause__ or c.__context__
    sys.exit(1)
