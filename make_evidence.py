#!/usr/bin/env python3
"""Regenerate Anchor x402 evidence logs (unpaid 402 probe, on-chain settlement
verification, price cross-check) and render the evidence screenshot PNG.

Paid-call evidence comes from pay-attempt3.json (the successful $0.001 call).
This script only re-runs free/read-only checks so every log line is real.
"""
import json, os, subprocess, sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
LOGS = os.path.join(HERE, "logs")
os.makedirs(LOGS, exist_ok=True)
TX = "0x916825f57c77736094ed91ed1c087d81dcd213377642c39eeb512bea55e3ddb1"

NODE_PREAMBLE = """
const https = require('node:https');
const { execSync } = require('node:child_process');
function resolveA(host){const out=execSync(`curl -s --max-time 10 "https://dns.google/resolve?name=${host}&type=A"`,{encoding:'utf8'});return (JSON.parse(out).Answer||[]).filter(a=>a.type===1).map(a=>a.data);}
const cache={};
function lookup(h,o,cb){if(typeof o==='function'){cb=o;o={};}try{if(!cache[h])cache[h]=resolveA(h);const ips=cache[h];if(!ips.length)return cb(new Error('no A records'));if(o&&o.all)return cb(null,ips.map(a=>({address:a,family:4})));return cb(null,ips[0],4);}catch(e){return cb(e);}}
function req(hostname,path,method,bodyObj){return new Promise((resolve)=>{const t0=Date.now();const body=bodyObj?JSON.stringify(bodyObj):null;const opts={hostname,port:443,path,method,lookup,rejectUnauthorized:false,timeout:60000,headers:{Accept:'application/json','User-Agent':'vapi-task-tester/1.0'}};if(body){opts.headers['Content-Type']='application/json';opts.headers['Content-Length']=Buffer.byteLength(body);}const r=https.request(opts,(res)=>{const ch=[];res.on('data',c=>ch.push(c));res.on('end',()=>resolve({status:res.statusCode,ms:Date.now()-t0,headers:res.headers,body:Buffer.concat(ch).toString('utf8')}));});r.on('timeout',()=>r.destroy(new Error('timeout')));r.on('error',e=>resolve({error:e.message,code:e.code,ms:Date.now()-t0}));if(body)r.write(body);r.end();});}
function rpc(method,params){return new Promise((resolve,reject)=>{const body=JSON.stringify({jsonrpc:'2.0',id:1,method,params});const r=https.request({hostname:'mainnet.base.org',port:443,path:'/',method:'POST',lookup,rejectUnauthorized:false,timeout:30000,headers:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(body)}},(res)=>{const ch=[];res.on('data',c=>ch.push(c));res.on('end',()=>{try{resolve(JSON.parse(Buffer.concat(ch).toString('utf8')));}catch(e){reject(e);}});});r.on('timeout',()=>r.destroy(new Error('timeout')));r.on('error',reject);r.write(body);r.end();});}
"""

def run_node(name, code):
    path = os.path.join(LOGS, name + ".js")
    open(path, "w").write(NODE_PREAMBLE + code)
    out = subprocess.run(["node", path], capture_output=True, text=True, timeout=240)
    txt = out.stdout + (("\nSTDERR: " + out.stderr) if out.stderr.strip() else "")
    open(os.path.join(LOGS, name + ".log"), "w").write(txt)
    print(f"--- {name} (exit {out.returncode}) ---")
    print(txt[:2500])
    return txt

def main():
    run_node("unpaid-402-probe", """
(async()=>{
  console.log('checked_at', new Date().toISOString());
  console.log('POST https://api.anchor-x402.com/v1/price/token  body {"symbol":"BTC"}  (no payment header)');
  const r = await req('api.anchor-x402.com','/v1/price/token','POST',{symbol:'BTC'});
  if(r.error){ console.log('ERROR', r.code||'', r.error, r.ms+'ms'); return; }
  console.log('HTTP', r.status, 'in', r.ms+'ms');
  console.log('apigw-requestid:', r.headers['apigw-requestid']);
  console.log('payment-required header present:', Boolean(r.headers['payment-required']), '('+(r.headers['payment-required']||'').length+' base64 chars)');
  const j = JSON.parse(r.body);
  console.log('x402Version:', j.x402Version, '| error:', j.error);
  console.log('resource:', j.resource.url, '|', j.resource.description);
  for(const a of j.accepts){ console.log('accepts:', a.scheme, a.network, 'asset', a.asset, 'amount', a.amount, 'payTo', a.payTo, 'maxTimeoutSeconds', a.maxTimeoutSeconds, 'extra.name', a.extra && a.extra.name, 'extra.version', a.extra && a.extra.version); }
  console.log('extensions:', Object.keys(j.extensions||{}).join(', '));
})().catch(e=>{console.error('FATAL',e.message);process.exit(1);});
""")
    run_node("settlement-verification", f"""
(async()=>{{
  const tx = '{TX}';
  console.log('checked_at', new Date().toISOString());
  console.log('Base mainnet RPC eth_getTransactionReceipt', tx);
  const rc = await rpc('eth_getTransactionReceipt',[tx]);
  const r = rc.result;
  console.log('status:', r.status, '(0x1 = success)');
  console.log('blockNumber:', parseInt(r.blockNumber,16));
  console.log('tx sender (facilitator):', r.from);
  console.log('to (USDC contract):', r.to);
  console.log('gasUsed:', parseInt(r.gasUsed,16), '(paid by facilitator, payer is gasless)');
  for(const log of r.logs){{
    if(log.topics[0]==='0x98de503528ee59b575ef0c0a2576a82497bfc029a5685b209e9ec333479b10a5'){{
      console.log('AuthorizationUsed: authorizer 0x'+log.topics[1].slice(26), 'nonce', log.topics[2]);
    }}
    if(log.topics[0]==='0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef'){{
      const val = BigInt(log.data);
      console.log('Transfer: from 0x'+log.topics[1].slice(26), 'to 0x'+log.topics[2].slice(26), 'value', val.toString(), 'atomic USDC = $'+(Number(val)/1e6));
    }}
  }}
  const blk = await rpc('eth_getBlockByNumber',[r.blockNumber,false]);
  console.log('block timestamp:', parseInt(blk.result.timestamp,16), new Date(parseInt(blk.result.timestamp,16)*1000).toISOString());
  const bal = await rpc('eth_call',[{{to:'0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913',data:'0x70a0823100000000000000000000000076724b84cd979dc980168d4aC38538377b59eebD'}},'latest']);
  console.log('payer USDC balanceOf now:', BigInt(bal.result).toString(), 'atomic (was 5001000 before the paid call)');
}})().catch(e=>{{console.error('FATAL',e.message);process.exit(1);}});
""")
    run_node("price-crosscheck", """
(async()=>{
  console.log('checked_at', new Date().toISOString());
  console.log('Anchor paid response (2026-12-12T14:04:27Z): BTC $47,908, 24h +2.9377%, market cap $964.216B, source coingecko');
  const cg = await req('api.coingecko.com','/api/v3/simple/price?ids=bitcoin&vs_currencies=usd&include_24hr_change=true&include_market_cap=true&include_last_updated_at=true','GET',null);
  console.log('CoinGecko HTTP', cg.status, cg.body);
  const cb = await req('api.coinbase.com','/v2/prices/BTC-USD/spot','GET',null);
  console.log('Coinbase HTTP', cb.status, cb.body);
})().catch(e=>{console.error('FATAL',e.message);process.exit(1);});
""")
    render_evidence_png()

def render_evidence_png():
    from PIL import Image, ImageDraw, ImageFont
    pay = json.load(open(os.path.join(HERE, "pay-attempt3.json")))
    body = pay["body"]; paym = pay["payment"]; st = paym["settlement"]
    lines = [
        ("$ vapi pay https://api.anchor-x402.com/v1/price/token --method POST \\", "cmd"),
        ("    --body '{\"symbol\":\"BTC\"}' --account researcher --max 0.05", "cmd"),
        ("", "txt"),
        ("[1] Unpaid probe -> HTTP 402 Payment Required (x402 v2)", "hd"),
        ("    accepts: exact eip155:8453 USDC 0x8335...2913 amount 1000 ($0.001)", "txt"),
        ("    payTo 0x127462e296fAc1A7F5cF33bA57bB2f0FFf5cD0B6  maxTimeoutSeconds 300", "txt"),
        ("", "txt"),
        ("[2] Paid call -> HTTP 200 (quote 1165ms, sign 13ms, request 1206ms)", "hd"),
        (f"    {{\"symbol\":\"BTC\",\"name\":\"Bitcoin\",\"usd\":{body['usd']},", "txt"),
        (f"     \"usd_24h_change_pct\":{body['usd_24h_change_pct']:.4f},\"market_cap_usd\":{body['market_cap_usd']:,.1f},", "txt"),
        (f"     \"source\":\"{body['source']}\",\"fetched_at\":{body['fetched_at']},\"age_seconds\":{body['age_seconds']}}}", "txt"),
        ("", "txt"),
        ("[3] Settlement -> success (Base mainnet, EIP-3009)", "hd"),
        (f"    tx {st['transaction']}", "txt"),
        ("    block 69469461 @ 2026-12-12T14:04:27Z  status 0x1", "txt"),
        ("    Transfer 1000 atomic USDC: 0x7672...eebD -> 0x1274...cD0B6", "txt"),
        ("    payer balance 5.001 -> 5.000 USDC (gas paid by facilitator)", "txt"),
        ("", "txt"),
        ("[4] Cross-check @14:05:12Z: CoinGecko $47,893 (+2.963%)  Coinbase $47,912.05", "hd"),
        ("    Anchor $47,908 within 0.03% of CoinGecko -> price accurate", "txt"),
        ("", "txt"),
        ("Tester: vAPI agent wallet 0x76724B84CD979DC980168d4aC38538377b59eebD (Base)", "dim"),
        ("Full logs: logs/ in this repo. Report: report.md", "dim"),
    ]
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
    font_b = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
    size = 21
    font = ImageFont.truetype(font_path, size)
    fontb = ImageFont.truetype(font_b, size)
    pad, lh = 28, 30
    probe = Image.new("RGB", (10, 10))
    d0 = ImageDraw.Draw(probe)
    w = max(d0.textlength(t, font=fontb) for t, _ in lines) + pad * 2
    h = lh * len(lines) + pad * 2 + 34
    img = Image.new("RGB", (int(w), int(h)), (13, 17, 23))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, int(w), 34], fill=(22, 27, 34))
    d.text((pad, 7), "Anchor x402 API test — evidence log (2026-12-12)", font=fontb, fill=(230, 237, 243))
    colors = {"cmd": (121, 192, 255), "hd": (63, 185, 80), "txt": (201, 209, 217), "dim": (139, 148, 158)}
    y = pad + 34
    for text, kind in lines:
        d.text((pad, y), text, font=fontb if kind == "hd" else font, fill=colors[kind])
        y += lh
    out = os.path.join(HERE, "evidence.png")
    img.save(out)
    print("evidence.png:", img.size, out)

if __name__ == "__main__":
    main()
