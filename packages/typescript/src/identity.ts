import { createHash, createPublicKey, X509Certificate, webcrypto, randomBytes } from "node:crypto";
import { mkdir, readFile, writeFile, stat, rename, open, link, unlink } from "node:fs/promises";
import { join } from "node:path";
import * as x509 from "@peculiar/x509";
export const digest=(b:Buffer)=>createHash("sha256").update(b).digest("hex");
export interface Invitation {format:string;peer_id:string;certificate_pem:string;cert_sha256:string}
export interface Trust {certificate_pem:string;cert_sha256:string;grants:string[];blocked:boolean}
export function inspect(pem:string) {
  const cert=new X509Certificate(pem);
  const key=cert.publicKey;
  if(key.asymmetricKeyType!=="ec" || key.asymmetricKeyDetails?.namedCurve!=="prime256v1" ||
    Date.now()<Date.parse(cert.validFrom) || Date.now()>Date.parse(cert.validTo)) throw Error("invalid certificate");
  return {id:digest(key.export({type:"spki",format:"der"})),fp:digest(cert.raw)};
}
export class Identity {
  id=""; fingerprint=""; cert=""; pem=""; trust:Record<string,Trust>=Object.create(null);
  constructor(public directory:string){}
  async init() {
    await mkdir(this.directory,{recursive:true,mode:0o700});
    if(process.platform!=="win32" && ((await stat(this.directory)).mode & 0o077)) throw Error("unsafe directory permissions");
    const path=join(this.directory,"identity.pem");
    try {this.pem=await readFile(path,"utf8");} catch(e:any) {
      if(e.code!=="ENOENT") throw e;
      x509.cryptoProvider.set(webcrypto as unknown as Crypto);
      const alg={name:"ECDSA",namedCurve:"P-256",hash:"SHA-256"};
      const keys=await webcrypto.subtle.generateKey(alg,true,["sign","verify"]);
      const spki=Buffer.from(await webcrypto.subtle.exportKey("spki",keys.publicKey));
      const cert=await x509.X509CertificateGenerator.createSelfSigned({
        serialNumber:randomBytes(16).toString("hex"),name:"CN="+digest(spki),keys:keys as unknown as CryptoKeyPair,
        signingAlgorithm:alg,notBefore:new Date(Date.now()-300000),notAfter:new Date(Date.now()+365*86400000),
        extensions:[new x509.BasicConstraintsExtension(false,undefined,true),
          new x509.KeyUsagesExtension(x509.KeyUsageFlags.digitalSignature,true),
          new x509.ExtendedKeyUsageExtension(["1.3.6.1.5.5.7.3.1","1.3.6.1.5.5.7.3.2"])]
      });
      const key=Buffer.from(await webcrypto.subtle.exportKey("pkcs8",keys.privateKey)).toString("base64").match(/.{1,64}/g)!.join("\n");
      this.pem=cert.toString("pem")+"\n-----BEGIN PRIVATE KEY-----\n"+key+"\n-----END PRIVATE KEY-----\n";
      const tmp=join(this.directory,"identity-"+randomBytes(12).toString("hex")+".tmp");
      const f=await open(tmp,"wx",0o600);
      try {
        try {await f.writeFile(this.pem); await f.sync();} finally {await f.close();}
        try {await link(tmp,path);} catch(e:any){if(e.code!=="EEXIST") throw e;}
      } finally {await unlink(tmp);}
      this.pem=await readFile(path,"utf8");
    }
    if(process.platform!=="win32" && ((await stat(path)).mode & 0o077)) throw Error("unsafe key permissions");
    this.cert=this.pem.match(/-----BEGIN CERTIFICATE-----[\s\S]*?-----END CERTIFICATE-----/)?.[0]+"\n";
    const info=inspect(this.cert); this.id=info.id; this.fingerprint=info.fp;
    try {this.trust=Object.assign(Object.create(null),JSON.parse(await readFile(join(this.directory,"trust.json"),"utf8")));}
    catch(e:any){if(e.code!=="ENOENT") throw e;}
    return this;
  }
  invite():Invitation {return {format:"googly-23-pair/1",peer_id:this.id,certificate_pem:this.cert,cert_sha256:this.fingerprint};}
  async save(){
    const tmp=join(this.directory,"trust-"+randomBytes(12).toString("hex")+".tmp");
    await writeFile(tmp,JSON.stringify(this.trust),{mode:0o600,flag:"wx"});
    await rename(tmp,join(this.directory,"trust.json"));
  }
  async pair(inv:Invitation,fp:string,grants:string[]=[]){
    const info=inspect(inv.certificate_pem);
    if(inv.format!=="googly-23-pair/1" || info.id!==inv.peer_id || info.id===this.id || info.fp!==fp || info.fp!==inv.cert_sha256) throw Error("fingerprint mismatch");
    this.trust[info.id]={certificate_pem:inv.certificate_pem,cert_sha256:fp,grants:[...grants],blocked:false};
    await this.save(); return info.id;
  }
}
