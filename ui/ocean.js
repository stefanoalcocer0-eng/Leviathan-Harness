/* The opening scene: thousands of small fish swimming as one leviathan. Raw WebGL 2, no libraries.
   Everything is computed on the graphics card. It draws only while the opening screen is showing,
   lowers its own detail on slow computers, and settles on a still picture if that is not enough. */
const Ocean=(canvas=>{
const gl=canvas.getContext('webgl2',{antialias:true,alpha:false,powerPreference:'low-power'})
const quiet=matchMedia('(prefers-reduced-motion: reduce)')
const idle={show(){},hide(){},split(){},scatter(){},night(){}}
if(!gl)return idle

/* ---------- The animal: a long hull, a hinged lower jaw, teeth, spines, flippers and a blade tail ---------- */
// Along the body, nose to tail: [position, top, bottom, half width]
const hull=[[0,.03,-.05,.05],[.035,.17,-.1,.24],[.09,.27,-.12,.38],[.145,.5,-.15,.52],[.19,.68,-.24,.68],[.25,.72,-.8,.78],[.34,.84,-1.02,.84],[.48,.76,-.84,.7],[.63,.56,-.54,.48],[.78,.36,-.3,.28],[.91,.2,-.15,.13],[1,.09,-.07,.05]]
const curve=(t,k)=>{let i=1;while(i<hull.length-1&&hull[i][0]<t)i++
 const a=hull[Math.max(0,i-2)],b=hull[i-1],c=hull[i],d=hull[Math.min(hull.length-1,i+1)],h=c[0]-b[0],u=(t-b[0])/h
 const m=(c[k]-a[k])/(c[0]-a[0])*h,n=(d[k]-b[k])/(d[0]-b[0]||1)*h
 return (2*u**3-3*u*u+1)*b[k]+(u**3-2*u*u+u)*m+(3*u*u-2*u**3)*c[k]+(u**3-u*u)*n}
const body=(u,v)=>{const a=v*Math.PI*2,s=Math.sin(a),t=u**1.25;return [-5+10*t,s*curve(t,s>0?1:2)*(s>0?1:-1),Math.cos(a)*curve(t,3)]}
const wing=(u,v,f)=>{const top=v<.5,c=top?v*2:2-v*2,s=u,[lead,trail,thick]=f.edge(s),x=lead+(trail-lead)*c
 return f.place(x,s,(top?1:-1)*thick*Math.sqrt(Math.max(0,c*(1-c)))*2)}
const tail=side=>({edge:s=>[4.35+1.75*s**1.3,4.95+1.2*s+.1*Math.sin(Math.PI*s),.1*(1-s*.85)],place:(x,s,h)=>[x,side*s*(side>0?1.9:1.35),h]})
const flipper=(side,at,long)=>({edge:s=>[.75*s**1.6,.8-.02*s,.1*(1-s*.8)],place:(x,s,h)=>[at+x*long+s*1.1*long,-.5-s*.95*long+h,side*(.6+s*1.75*long)]})
const spine=(at,tall)=>({edge:s=>[s*tall*1.05,.62+s*(tall*1.05-.6),.07*(1-s*.9)],place:(x,s,h)=>[at+x,curve((at+5)/10,1)*.93+s*tall,h]})
const spines=[[-2.95,.34],[-2.5,.55],[-1.95,.78],[-1.35,.95],[-.7,1],[-.05,.92],[.6,.8],[1.2,.66],[1.8,.54],[2.35,.42],[2.9,.33],[3.4,.25]]
// The lower jaw swings on a hinge at the back of the mouth.
const jaw=(u,v)=>{const a=v*Math.PI*2,c=Math.sin(a),wide=.1+.54*Math.sqrt(u),deep=.12+.46*u**1.3;return [-4.86+2.1*u**.9,-.2+(c>0?.05:deep)*c,Math.cos(a)*wide*(u<.02?.3:1)]}
const both=f=>[1,-1].map(f)
const surfaces=[[body,110,44,0],[jaw,30,26,3],...both(k=>[(u,v)=>wing(u,v,tail(k)),16,16,1]),...both(k=>[(u,v)=>wing(u,v,flipper(k,-2.1,1)),18,14,2]),...both(k=>[(u,v)=>wing(u,v,flipper(k,1.5,.5)),10,10,2]),...spines.map(x=>[(u,v)=>wing(u,v,spine(...x)),8,10,1])]
const sub=(a,b)=>[a[0]-b[0],a[1]-b[1],a[2]-b[2]],cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],size=a=>Math.hypot(...a),unit=a=>{const l=size(a)||1;return a.map(x=>x/l)}
const skin=[],index=[],patches=[]
for(const [f,nu,nv,kind] of surfaces){
 const base=skin.length/7,at=[]
 for(let i=0;i<=nu;i++)for(let j=0;j<=nv;j++){const p=f(i/nu,j/nv);at.push(p)}
 const g=(i,j)=>at[Math.min(nu,Math.max(0,i))*(nv+1)+((j%nv)+nv)%nv]
 for(let i=0;i<=nu;i++)for(let j=0;j<=nv;j++){
  const p=at[i*(nv+1)+j];let n=unit(cross(sub(g(i,j+1),g(i,j-1)),sub(g(i+1,j),g(i-1,j))))
  const out=kind===0?[0,p[1]+.1,p[2]]:kind===3?[0,p[1]+.3,p[2]]:[0,j/nv<.5?1:-1,0]
  if(kind===1){n=[0,0,j/nv<.5?1:-1]}else if(n[0]*out[0]+n[1]*out[1]+n[2]*out[2]<0)n=n.map(x=>-x)
  skin.push(...p,...n,kind)
  if(i<nu&&j<nv){const a=base+i*(nv+1)+j,b=a+nv+1;index.push(a,b,a+1,a+1,b,b+1)
   const q=at[(i+1)*(nv+1)+j],r=at[i*(nv+1)+j+1],s=at[(i+1)*(nv+1)+j+1]
   patches.push([(size(cross(sub(q,p),sub(r,p)))+size(cross(sub(q,s),sub(r,s))))/2,p,q,r,s,n,kind])}}}
// Teeth: thin cones on both jaws. Kinds 10 and 13 are bone and follow the skull and the jaw.
for(const low of [0,1])for(const side of [1,-1])for(let i=0;i<15;i++){
 const u=i/14,x=low?-4.74+1.5*u:-4.9+1.62*u,t=(x+5)/10,long=(.2+.2*Math.abs(Math.sin(i*2.3+low)))*(i===2||i===5?1.55:1)*(1-.35*u),thick=.05+.02*(i%2)
 const root=low?[x,-.19,side*(.1+.54*Math.sqrt(((x+4.86)/2.1)**(1/.9)))*.9]:[x,-.09,side*curve(t,3)*.9]
 const tip=[root[0]-.06+.1*u,root[1]+(low?long:-long),root[2]*1.03],base=skin.length/7
 for(let k=0;k<5;k++){const a=k/5*Math.PI*2;skin.push(root[0]+Math.cos(a)*thick,root[1],root[2]+Math.sin(a)*thick,Math.cos(a),0,Math.sin(a),low?13:10)}
 skin.push(...tip,0,low?1:-1,0,low?13:10)
 for(let k=0;k<5;k++)index.push(base+k,base+(k+1)%5,base+5)}
const most=9000,fish=new Float32Array(most*11);let seed=7
const random=()=>{seed=seed*16807%2147483647;return seed/2147483647}
let total=0;const sums=patches.map(p=>total+=p[0])
for(let i=0;i<most;i++){
 const want=random()*total;let lo=0,hi=sums.length-1;while(lo<hi){const m=lo+hi>>1;sums[m]<want?lo=m+1:hi=m}
 const [,p,q,r,s,n,kind]=patches[lo],u=random(),v=random(),pos=[0,1,2].map(k=>(p[k]*(1-u)+q[k]*u)*(1-v)+(r[k]*(1-u)+s[k]*u)*v)
 fish.set([...pos,...n,random(),random(),random(),random(),kind],i*11)}

/* ---------- Shaders ---------- */
const shared=`#version 300 es
precision highp float;
uniform float T,form,split,night,push,dive,bite;uniform vec2 res;uniform vec3 eye,ray;uniform mat3 turn;uniform float zoom,lift;uniform mat4 lens;
const vec3 SUN=vec3(.28,.9,.42);
vec3 water(float y){ // y: 0 bottom, 1 top
 vec3 top=mix(vec3(.055,.27,.35),vec3(.022,.13,.18),night),mid=mix(vec3(.014,.115,.17),vec3(.006,.05,.08),night),low=mix(vec3(.002,.018,.035),vec3(.001,.007,.014),night);
 return y>.5?mix(mid,top,smoothstep(.5,1.05,y)):mix(low,mid,smoothstep(0.,.5,y));}
float hash(float n){return fract(sin(n*127.1)*43758.5453);}
float wob(float x){float i=floor(x),f=fract(x);f=f*f*(3.-2.*f);return mix(hash(i),hash(i+1.),f);}
float light(vec2 p){p*=1.7;float c=0.;for(int i=0;i<3;i++){p+=vec2(sin(p.y*1.3+T*.5),cos(p.x*1.2-T*.42));c+=abs(sin(p.x)*cos(p.y));}return pow(1.-c/3.,3.)*2.6;}
`
const swim=`
vec3 swim(vec3 p,float kind,float g,out float slope){
 if(kind>2.5&&kind<4.||kind>12.){float a=.16+.07*sin(T*.8+g*split*2.)+bite*.46,c=cos(a),s=sin(a);vec2 d=p.xy-vec2(-2.75,-.2);p.xy=vec2(-2.75,-.2)+vec2(c*d.x-s*d.y,s*d.x+c*d.y);}
 else if(p.x<-2.4&&(kind<.5||kind>9.)){float a=-(.05+bite*.22)*smoothstep(-2.4,-3.2,p.x),c=cos(a),s=sin(a);vec2 d=p.xy-vec2(-2.6,.1);p.xy=vec2(-2.6,.1)+vec2(c*d.x-s*d.y,s*d.x+c*d.y);}
 float a=clamp((p.x+5.)/10.,0.,1.15),A=.04+.95*a*a,ph=p.x*.62-T*1.15-g*split*1.7;
 p.z+=A*sin(ph);p.y+=A*.28*sin(ph*.8+1.);slope=A*.62*cos(ph);
 if(kind>1.5&&kind<2.5){float s=clamp((abs(p.z)-.6)/1.75,0.,1.);p.y+=s*s*.5*sin(T*.7-g*split);}
 return p;}
// One animal, or three smaller ones. g is the group: 0, 1 or 2.
vec3 place(vec3 p,float g){
 vec3 at=g<.5?vec3(-2.6,1.2,-.6):g<1.5?vec3(2.7,.9,1.4):vec3(-.2,-1.5,.6);
 return mix(p,p*.52+at,split);}
vec3 world(vec3 p){return turn*(p*zoom)+vec3(0.,lift,0.)+vec3(dive*.6,-dive*.5,dive*dive*11.);}
`
const program=(vs,fs)=>{const p=gl.createProgram();for(const [k,s] of [[gl.VERTEX_SHADER,vs],[gl.FRAGMENT_SHADER,fs]]){const h=gl.createShader(k);gl.shaderSource(h,s);gl.compileShader(h);if(!gl.getShaderParameter(h,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(h));gl.attachShader(p,h)}
 gl.linkProgram(p);if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(p));const at={};return {p,at:n=>n in at?at[n]:at[n]=gl.getUniformLocation(p,n)}}
let back,snow,core,school,eyes
try{
back=program(shared+`void main(){gl_Position=vec4(vec2(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.),.9999,1.);}`,shared+`out vec4 c;
float ridge(float x,float k){return wob(x*2.+k)*.6+wob(x*5.+k*3.)*.28+wob(x*13.+k)*.12;}
void main(){vec2 u=gl_FragCoord.xy/res;float wide=res.x/res.y;vec3 k=water(u.y);
 vec2 d=vec2((u.x-.66)*wide,1.42-u.y);float a=d.x/d.y;
 float beams=wob(a*9.+T*.07)*wob(a*21.-T*.11)*1.5+.3*wob(a*46.+T*.16)*wob(a*9.);
 k+=mix(vec3(.13,.34,.36),vec3(.05,.16,.19),night)*beams*smoothstep(.18,1.05,u.y)*exp(-abs(a)*1.3)*.7;
 k+=vec3(.4,.65,.62)*mix(.16,.07,night)*exp(-dot(d,d)*2.4);
 float x=u.x*wide+eye.x*.02;
 float far=.10+.13*ridge(x*.9+eye.x*.02,3.)+.05*abs(u.x-.5),near=-.05+.16*ridge(x*1.1+eye.x*.05,11.);
 k=mix(k,water(.24)*.92,smoothstep(.05,-.05,u.y-far)*.6);
 k=mix(k,water(0.)*.8,smoothstep(.02,-.02,u.y-near)*.8);
 k*=1.-.22*dot(u-.5,u-.5)*2.;
 k+=(hash(dot(gl_FragCoord.xy,vec2(.7548,.5698))+fract(T))-.5)/200.;c=vec4(k,1.);}`)
snow=program(shared+`out float a;void main(){float i=float(gl_VertexID);vec3 p=vec3(hash(i)-.5,fract(hash(i+.3)-T*.006*(1.+hash(i+.7)))-.5,hash(i+.5)-.5)*vec3(26.,15.,18.);p.x+=sin(T*.2+i)*.4;
 vec4 q=lens*vec4(p-eye,1.);gl_Position=q;gl_PointSize=clamp(res.y*.022/q.w,1.,9.);a=.16+.3*hash(i+.9);}`,shared+`in float a;out vec4 c;void main(){float d=length(gl_PointCoord-.5);c=vec4(.8,.95,1.,a*smoothstep(.5,.0,d));}`)
core=program(shared+swim+`layout(location=0)in vec3 p;layout(location=1)in vec3 n;layout(location=2)in float kind;uniform float g;out vec3 N,W;out vec4 q;out float B,M;
void main(){float s;B=step(9.,kind);M=B>.5?abs(n.y):(kind>2.5?smoothstep(.3,.9,n.y):kind<.5?smoothstep(-3.,-3.3,p.x)*smoothstep(-.3,-.9,n.y):0.);vec3 b=swim(p-n*.05*(1.-B),kind,g,s);W=world(place(b,g));N=turn*n;q=lens*vec4(W-eye,1.);gl_Position=q;}`,shared+`in vec3 N,W;in vec4 q;in float B,M;out vec4 c;
void main(){vec3 n=normalize(N);if(!gl_FrontFacing)n=-n;vec3 away=W-eye;away-=ray*dot(away,ray);float gone=exp(-dot(away,away)*.75)*push;
 float lit=max(0.,dot(normalize(N),SUN));vec3 k=mix(vec3(.008,.035,.05),vec3(.035,.13,.17),lit);
 if(B>.5)k=vec3(.80,.80,.66)*(.42+.6*max(lit,.55*max(0.,N.z)))*mix(.55,1.,M);
 else if(M>0.)k=mix(k,vec3(.10,.008,.006),M*.85);
 k*=mix(1.,.75,night);
 float y=q.y/q.w*.5+.5;k=mix(k,water(y),clamp((q.w-11.)*.05,0.,.8));
 c=vec4(k,smoothstep(.62,1.,form)*(1.-gone*.92*(1.-B)));}`)
school=program(shared+swim+`layout(location=0)in vec3 v;layout(location=1)in vec3 p;layout(location=2)in vec3 n;layout(location=3)in vec4 r;layout(location=4)in float kind;out vec3 k;
vec3 roam(float t){float a=r.x*6.283+t*(.16+.1*r.y),R=3.4+5.*r.z;return vec3(cos(a)*R*1.45,(r.w-.5)*5.+sin(a*2.+r.y*6.)*.9,sin(a)*R*.75-1.5);}
void main(){
 float g=floor(r.y*2.999),s;
 vec3 b=swim(p+n*(.02+.035*sin(T*1.7+r.y*40.)),kind,g,s);vec3 home=world(place(b,g));
 vec3 N=turn*n,run=turn*normalize(vec3(-1.,-s*.25,-s));
 float f=smoothstep(0.,1.,clamp((form*1.6-r.x*.6),0.,1.));
 vec3 free=roam(T),fly=normalize(roam(T+.05)-free);
 vec3 w=mix(free,home,f);w+=vec3(sin(f*3.14+r.z*6.),cos(r.w*6.+f*3.),sin(r.x*9.))*sin(f*3.1416)*.9;
 vec3 head=normalize(mix(fly,run,f)+vec3(0.,.001,0.));
 vec3 away=w-eye;away-=ray*dot(away,ray);float near=exp(-dot(away,away)*.62)*push;vec3 out_=normalize(away+N*.35+.001);
 w+=(out_+N*.5)*near*(1.1+.8*r.z);head=normalize(head+out_*near*1.6);
 vec3 Z=normalize(mix(vec3(.2,.1,1.),N,f*(1.-near*.6))+vec3(0.,0.,.001));vec3 X=-head;Z=normalize(Z-X*dot(Z,X)+vec3(1e-4));vec3 Y=cross(Z,X);
 float big=(kind>2.5?.8:1.)*(.125+.085*r.z)*mix(1.,.72,split*f)*mix(1.15,1.,f)*zoom;
 vec3 o=v;o.z+=sin(T*(9.+r.x*4.)+r.w*6.+v.x*4.)*.13*(v.x+.35);
 w+=(X*o.x+Y*o.y+Z*o.z)*big;
 vec4 q=lens*vec4(w-eye,1.);gl_Position=q;
 float lit=max(0.,dot(N,SUN)),up=n.y*.5+.5;
 vec3 whale=mix(vec3(.36,.54,.54),vec3(.055,.16,.20),smoothstep(.12,.55,up+.09*sin(p.x*3.+r.x*2.)));
 whale*=.42+1.15*lit+.22*sin(r.z*30.);whale+=vec3(.35,.62,.62)*light(home.xz*.8+home.y*.3)*lit*lit*.5;
 whale+=vec3(.30,.55,.58)*pow(1.-abs(dot(N,normalize(eye-home))),3.)*(.25+.75*up)*.5; // light catching the outline
 whale*=mix(1.,.55,smoothstep(.55,1.,abs(sin(p.x*2.6+p.y*1.4)))*step(p.x,3.)*.8); // dark bars down the flank
 if(kind<.5||kind>2.5){float fire=length(vec3(p.x+3.42,p.y-.36,abs(p.z)-.5));whale+=vec3(1.,.26,.05)*exp(-fire*fire*9.)*(.55+bite*.6);
  if(kind>2.5&&n.y>.4||kind<.5&&p.x<-3.1&&n.y<-.6)whale=vec3(.13,.012,.01);}
 vec3 silver=mix(vec3(.04,.17,.23),vec3(.52,.74,.76),.5+.5*sin(r.w*20.+T*.8+w.x));
 k=mix(silver*.85,whale,f);
 k+=vec3(.8,.95,.95)*pow(abs(sin(T*.9+r.w*60.+p.x*.5)),40.)*.4*(1.-.6*f+near);
 vec3 team=g<.5?vec3(.95,.30,.18):g<1.5?vec3(.85,.72,.42):vec3(.30,.72,.72);
 k=mix(k,team*(.35+.95*(lit*.8+.25)),split*f*.6);
 k*=mix(1.,.72,night);
 float y=q.y/q.w*.5+.5;k=mix(k,water(y),clamp((q.w-11.)*.055,0.,.88));
}`,shared+`in vec3 k;out vec4 c;void main(){c=vec4(k,1.);}`)
eyes=program(shared+swim+`uniform float pairs;out float a;void main(){float g=floor(float(gl_VertexID)/2.),s,z=gl_VertexID%2==0?1.:-1.;vec3 b=swim(vec3(-3.42,.36,z*.56),0.,g,s);
 vec3 W=world(place(b,g));vec3 N=turn*normalize(vec3(-.45,.25,z));float face=smoothstep(-.12,.3,dot(N,normalize(eye-W)));vec4 q=lens*vec4(W+N*.12-eye,1.);gl_Position=q;
 float blink=1.-.95*smoothstep(.985,1.,sin(T*.55+g*2.));gl_PointSize=res.y*mix(3.1,1.7,split)*zoom/q.w*(1.+bite*.5);a=face*blink*smoothstep(.75,1.,form);}`,shared+`in float a;out vec4 c;
void main(){vec2 p=(gl_PointCoord-.5)*2.;float d=length(p);vec2 e=p*vec2(7.6,12.);e.y+=e.x*.35;float iris=smoothstep(1.15,.75,length(e)),slit=smoothstep(.10,.24,abs(e.x-e.y*.12));
 vec3 k=vec3(1.,.20,.03)*(exp(-d*d*16.)*.4+exp(-d*7.)*.3)*smoothstep(1.,.5,d);k+=mix(vec3(1.,.42,.05),vec3(1.,.9,.55),smoothstep(1.,.2,length(e)))*iris*slit*1.1;c=vec4(k*a,1.);}`)
}catch(err){console.warn('Ocean is off:',err.message);return idle}

const buffer=(data,kind=gl.ARRAY_BUFFER)=>{const b=gl.createBuffer();gl.bindBuffer(kind,b);gl.bufferData(kind,data,gl.STATIC_DRAW);return b}
const attr=(at,n,stride,off,div=0)=>{gl.enableVertexAttribArray(at);gl.vertexAttribPointer(at,n,gl.FLOAT,false,stride*4,off*4);gl.vertexAttribDivisor(at,div)}
const none=gl.createVertexArray(),coreV=gl.createVertexArray(),fishV=gl.createVertexArray()
gl.bindVertexArray(coreV);buffer(new Float32Array(skin));attr(0,3,7,0);attr(1,3,7,3);attr(2,1,7,6);buffer(new Uint16Array(index),gl.ELEMENT_ARRAY_BUFFER)
const P=[[-.5,0,0],[-.08,.17,0],[-.08,-.17,0],[-.1,0,.1],[-.1,0,-.1],[.3,0,0],[.52,.17,0],[.52,-.17,0]],faces=[0,1,3,0,3,2,0,4,1,0,2,4,1,5,3,3,5,2,1,4,5,4,2,5,5,6,7]
gl.bindVertexArray(fishV);buffer(new Float32Array(faces.flatMap(i=>P[i])));attr(0,3,3,0)
buffer(fish);attr(1,3,11,0,1);attr(2,3,11,3,1);attr(3,4,11,6,1);attr(4,1,11,10,1)

/* ---------- Motion ---------- */
let on=false,frame=0,last=0,T=20,slow=0,seen=0,level=0,still=quiet.matches
const now={form:still?1:0,split:0,night:0,push:0,dive:0,bite:0,x:0,y:0,sx:0,sy:0},goal={form:1,split:0,night:0,push:0,dive:0,bite:0,x:0,y:0}
const levels=[[9000,1.6],[6000,1.1],[3600,.8]]
function fit(){const d=Math.min(devicePixelRatio||1,levels[level][1]),w=Math.max(1,Math.round(canvas.clientWidth*d)),h=Math.max(1,Math.round(canvas.clientHeight*d));if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}}
function draw(){
 fit();const w=canvas.width,h=canvas.height,wide=w/h,near=.1,far=80,f=1/Math.tan(.33)
 const lens=[f/wide,0,0,0,0,f,0,0,0,0,(far+near)/(near-far),-1,0,0,2*far*near/(near-far),0]
 const eye=[now.sx*.7,now.sy*.35,13],ndc=[now.x,now.y],d=unit([ndc[0]*wide/f,ndc[1]/f,-1])
 const yaw=(.62-now.sx*.2+Math.sin(T*.13)*.09)*(1-now.dive)+1.42*now.dive,pitch=.1-now.sy*.1+Math.sin(T*.17)*.03,roll=Math.sin(T*.21)*.06
 const cy=Math.cos(yaw),sy=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch),cr=Math.cos(roll),sr=Math.sin(roll)
 const mul=(a,b)=>{const o=[];for(let c=0;c<3;c++)for(let r=0;r<3;r++)o.push(a[r]*b[c*3]+a[3+r]*b[c*3+1]+a[6+r]*b[c*3+2]);return o}
 const turn=mul(mul([1,0,0,0,cp,sp,0,-sp,cp],[cy,0,-sy,0,1,0,sy,0,cy]),[1,0,0,0,cr,sr,0,-sr,cr])
 const zoom=Math.min(1.16,13/f*wide*.9/(wide<.8?5.5:5.1)),lift=wide<.8?1.1:.45
 const use=o=>{gl.useProgram(o.p);const u=o.at;gl.uniform1f(u('T'),T);for(const k of ['form','split','night','push','dive','bite'])gl.uniform1f(u(k),now[k]);gl.uniform2f(u('res'),w,h);gl.uniform3fv(u('eye'),eye);gl.uniform3fv(u('ray'),d);gl.uniformMatrix3fv(u('turn'),false,turn);gl.uniform1f(u('zoom'),zoom);gl.uniform1f(u('lift'),lift);gl.uniformMatrix4fv(u('lens'),false,lens);return u}
 gl.viewport(0,0,w,h);gl.clear(gl.DEPTH_BUFFER_BIT);gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA)
 gl.disable(gl.BLEND);gl.bindVertexArray(none);use(back);gl.depthMask(false);gl.drawArrays(gl.TRIANGLES,0,3);gl.depthMask(true)
 gl.bindVertexArray(fishV);use(school);gl.drawArraysInstanced(gl.TRIANGLES,0,faces.length,levels[level][0])
 if(now.form>.62){gl.enable(gl.BLEND);gl.bindVertexArray(coreV);const u=use(core);for(let g=0;g<(now.split>.02?3:1);g++){gl.uniform1f(u('g'),g);gl.drawElements(gl.TRIANGLES,index.length,gl.UNSIGNED_SHORT,0)}}
 gl.enable(gl.BLEND);gl.depthMask(false);gl.bindVertexArray(none);if(now.form>.7){use(eyes);gl.blendFunc(gl.ONE,gl.ONE);gl.drawArrays(gl.POINTS,0,now.split>.02?6:2);gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA)}
 use(snow);gl.drawArrays(gl.POINTS,0,170);gl.depthMask(true)}
function step(dt){T+=dt
 const to=(k,rate)=>now[k]+=(goal[k]-now[k])*(1-Math.exp(-dt*rate))
 now.form+=Math.sign(goal.form-now.form)*Math.min(Math.abs(goal.form-now.form),dt*(goal.form>now.form?.42:1.9))
 to('split',2.6);to('night',5);to('push',goal.push>now.push?7:2.2);to('bite',goal.bite>now.bite?7:2.4);if(goal.dive)now.dive=Math.min(1,now.dive+dt*(.5+3.2*now.dive));else to('dive',9);to('x',9);to('y',9)
 now.sx+=(goal.x-now.sx)*(1-Math.exp(-dt*1.6));now.sy+=(goal.y-now.sy)*(1-Math.exp(-dt*1.6))}
function tick(t){frame=0;if(!on||document.hidden)return
 const dt=last?(t-last)/1000:.016;last=t
 step(Math.min(dt,.05));draw()
 // Judge speed on settled frames only, then trade detail for smoothness.
 if(++seen>20&&dt<1){slow=slow*.92+dt*.08;if(seen>60&&slow>.03){if(level<levels.length-1){level++;seen=0;slow=0}else if(slow>.055&&now.form>=1){still=true;return}}}
 frame=requestAnimationFrame(tick)}
function wake(){last=0;if(still){now.form=1;for(const k of ['split','night','dive'])now[k]=goal[k];draw();return}if(on&&!frame)frame=requestAnimationFrame(tick)}
let settle=0
const calm=()=>{goal.push=0}
addEventListener('pointermove',ev=>{if(!on)return;goal.x=ev.clientX/innerWidth*2-1;goal.y=1-ev.clientY/innerHeight*2;goal.push=ev.target===canvas||ev.target.closest?.('#home')?1:0;clearTimeout(settle);settle=setTimeout(calm,1400)},{passive:true})
document.documentElement.addEventListener('pointerleave',calm)
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&on)wake()})
addEventListener('resize',()=>{if(on&&still)draw()})
quiet.addEventListener('change',()=>{still=quiet.matches;if(on)wake()})
canvas.addEventListener('webglcontextlost',ev=>{ev.preventDefault();on=false;canvas.style.visibility='hidden'})
let sleep=0
return {
 show(){clearTimeout(sleep);if(goal.dive){goal.dive=now.dive=0;now.form=still?1:.35}goal.bite=0;on=true;wake()},
 hide(){goal.dive=goal.bite=1;clearTimeout(sleep);sleep=setTimeout(()=>{on=false;now.dive=1},1000)}, // It strikes, then leaves the graphics card to the model.
 split(yes){goal.split=yes?1:0;if(on)wake()},
 scatter(){if(still)return;goal.bite=1;setTimeout(()=>goal.bite=0,520)}, // A snap of the jaws
 night(yes){goal.night=yes?1:0;if(!last)now.night=goal.night;if(on)wake()},
 pose(o){Object.assign(now,o);Object.assign(goal,o);if(o.T)T=o.T;draw()}}
})(document.getElementById('ocean'))
