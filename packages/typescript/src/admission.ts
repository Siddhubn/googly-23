/** Bounded per-source TCP admission before TLS authentication. */
export class SourceRateLimiter {
  private sources=new Map<string,{tokens:number;at:number}>();
  constructor(private rate=64,private burst=128,private maxSources=256){}
  allow(source:string,now=performance.now()/1000):boolean {
    const previous=this.sources.get(source);
    this.sources.delete(source);
    const tokens=previous===undefined?this.burst:Math.min(this.burst,
      previous.tokens+Math.max(0,now-previous.at)*this.rate);
    const allowed=tokens>=1;
    this.sources.set(source,{tokens:allowed?tokens-1:tokens,at:now});
    if(this.sources.size>this.maxSources)this.sources.delete(this.sources.keys().next().value!);
    return allowed;
  }
  clear(){this.sources.clear();}
}
