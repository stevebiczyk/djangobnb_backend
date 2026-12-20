// Local rehearsal only. Never bind to a public interface.
const https=require("node:https"),http=require("node:http"),net=require("node:net"),fs=require("node:fs");
const host="127.0.0.1",tls={key:fs.readFileSync("localhost.key"),cert:fs.readFileSync("localhost.pem")};
for(const port of [3701,8701]){
  function target() {
    if(port===3701) return 3700;
    const mode=fs.readFileSync("active.txt","utf8").trim();
    return {stage:8700,baseline:8702,restore:8703}[mode] || 8700;
  }
  const server=https.createServer(tls,(req,res)=>{
    const headers={...req.headers,host:host+":"+port,"x-forwarded-proto":"https","x-forwarded-host":host+":"+port,"x-forwarded-port":String(port),"x-forwarded-for":host};
    const upstream=http.request({host,port:target(),path:req.url,method:req.method,headers},r=>{
      res.writeHead(r.statusCode,r.headers);r.pipe(res);
    });
    upstream.on("error",()=>{res.writeHead(502);res.end()});
    req.pipe(upstream);
  });
  if(port===8701)server.on("upgrade",(req,socket,head)=>{
    const conn=net.connect(target(),host,()=>{
      conn.write("GET "+req.url+" HTTP/1.1\r\n"+Object.entries(req.headers).filter(([k])=>!k.startsWith("x-forwarded")).map(([k,v])=>k+": "+v+"\r\n").join("")+"X-Forwarded-Proto: https\r\n\r\n");
      if(head.length) conn.write(head);
      socket.pipe(conn).pipe(socket);
    });
    conn.on("error",()=>socket.destroy());
    socket.on("error",()=>conn.destroy());
  });
  server.listen(port,host);
}
