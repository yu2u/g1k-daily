import sys, os, json, base64, mimetypes, urllib.request, urllib.error, uuid
sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_json_response
from blake3 import blake3
BASE="https://api.cloudflare.com/client/v4"; ACC="719651c915da05e77f480e82d9ff4aec"
PROJ=sys.argv[1]; DIST=sys.argv[2]
def req_with(path, method="GET", body=None, ctype=None, auth="surrogate", jwt=None):
    r = urllib.request.Request(BASE+path, data=body, method=method)
    if ctype: r.add_header("Content-Type", ctype)
    if auth=="surrogate": add_surrogate_to_request(r, "custom.cloudflare", allowed_hosts=["api.cloudflare.com"])
    else: r.add_header("Authorization", f"Bearer {jwt}")
    try:
        with urllib.request.build_opener().open(r, timeout=120) as resp: return resp.status, read_json_response(resp)
    except urllib.error.HTTPError as e: return e.code, e.read().decode("utf-8","replace")[:500]
def file_hash(path, data):
    ext = os.path.splitext(path)[1].lstrip(".")
    return blake3((base64.b64encode(data).decode() + ext).encode()).hexdigest()[:32]
files=[]
for root,_,names in os.walk(DIST):
    for n in names:
        full=os.path.join(root,n); rel="/"+os.path.relpath(full,DIST).replace(os.sep,"/")
        data=open(full,"rb").read(); files.append((rel, file_hash(full,data), full, data))
print("files:", [(r,h) for r,h,_,_ in files])
st,res = req_with(f"/accounts/{ACC}/pages/projects/{PROJ}/upload-token")
jwt=(res.get("result") or {}).get("jwt"); assert jwt
hashes=[h for _,h,_,_ in files]
st,res = req_with("/pages/assets/check-missing","POST",json.dumps({"hashes":hashes}).encode(),"application/json",auth="jwt",jwt=jwt)
missing=(res.get("result") or []) if isinstance(res,dict) else hashes
print("missing:", len(missing), "of", len(hashes))
if missing:
    payload=[{"key":h,"value":base64.b64encode(d).decode(),"metadata":{"contentType": mimetypes.guess_type(f)[0] or "application/octet-stream"},"base64":True} for _,h,f,d in files if h in missing]
    st,res = req_with("/pages/assets/upload","POST",json.dumps(payload).encode(),"application/json",auth="jwt",jwt=jwt)
    print("upload:", st, str(res)[:200])
st,res = req_with("/pages/assets/upsert-hashes","POST",json.dumps({"hashes":hashes}).encode(),"application/json",auth="jwt",jwt=jwt)
print("upsert:", st)
manifest={rel:h for rel,h,_,_ in files}
boundary="----muse"+uuid.uuid4().hex
body=(f"--{boundary}\r\nContent-Disposition: form-data; name=\"manifest\"\r\n\r\n{json.dumps(manifest)}\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"branch\"\r\n\r\nmain\r\n--{boundary}--\r\n").encode()
st,res = req_with(f"/accounts/{ACC}/pages/projects/{PROJ}/deployments","POST",body,f"multipart/form-data; boundary={boundary}")
print("deploy:", st, (res.get("result") or {}).get("url") if isinstance(res,dict) else str(res)[:200])
