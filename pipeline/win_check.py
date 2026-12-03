import sys
print(sys.version)
try:
    import httpx
    print("httpx OK", httpx.__version__)
except ImportError as e:
    print("httpx MISSING")
try:
    import playwright
    print("playwright OK")
except ImportError:
    print("playwright MISSING")
