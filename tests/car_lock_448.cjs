const vm=require("vm"),fs=require("fs");
const html=fs.readFileSync(process.argv[2],"utf8");
const js=[...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m=>m[1]).join("\n");
const any=()=>new Proxy(function(){},{get:(t,k)=>k===Symbol.toPrimitive?()=>"":k==="then"?undefined:any(),apply:()=>any(),construct:()=>any(),set:()=>true});
const store={};
const ctx={EPScenes:any(),console,setTimeout:()=>0,setInterval:()=>0,clearTimeout(){},clearInterval(){},URLSearchParams,Intl,Date,Math,JSON,
 location:{search:"?lang=da",hash:"",pathname:"/"},navigator:{language:"da",userAgent:"node"},
 localStorage:{getItem:k=>store[k]??null,setItem:(k,v)=>store[k]=v,removeItem(){}},sessionStorage:{getItem:()=>null,setItem(){}},
 document:any(),window:any(),fetch:()=>new Promise(()=>{}),matchMedia:()=>({matches:false,addEventListener(){}}),
 MutationObserver:function(){return{observe(){}}},ResizeObserver:function(){return{observe(){}}},IntersectionObserver:function(){return{observe(){}}},
 requestAnimationFrame:()=>0,addEventListener(){},CSS:{supports:()=>true},performance:{now:()=>0},HTMLElement:function(){},Element:function(){},Event:function(){},CustomEvent:function(){}};
vm.createContext(ctx);
vm.runInContext(js+"\n;globalThis.__t={carLocked,set:(s,d)=>{settings=s;data=d;}};",ctx,{timeout:5000});
const t=ctx.__t;
const chargers=[{name:"Garage A",power:"sensor.a",plug:"sensor.ap",charger_kw:11,ready:"06:00"},{name:"Garage B",power:"sensor.b",plug:"sensor.bp",need_kwh:50,charger_kw:11,ready:"07:00"}];
const cars=chargers.map((c,i)=>({n:i+2,name:c.name,plug:false,power:0,soc:null,soc_known:false,cap:c.need_kwh??20,car:null,full:false}));
const flow={plug:true,ev:0,cars:chargers.map(c=>({name:c.name,power:0,plug:false,session_kwh:3,soc:null}))};
const st={settings:{chargers,cars:[]}};
const d={settings:st.settings,flow,cars,engine:{cars:[]},plan:{hours:[]},ev:{soc_known:false,cap:30,name:"",car:null,session_kwh:1}};
t.set(st,d);
const out={};
for(const k of ["Bilen","Garage A","Garage B"]){store.ep_carlock=k;const h=t.carLocked(d,flow);out[k]={cap:/data-chgcap|data-ev="cap"/.test(h),ready:/data-chgready|data-ev="ready"|evtime/.test(h)};}
flow.plug=false;store.ep_carlock="Bilen";{const h=t.carLocked(d,flow);out.mainUnplugged={cap:/data-ev="cap"/.test(h)};}
console.log(JSON.stringify(out));
