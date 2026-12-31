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
vm.runInContext(js+"\n;globalThis.__t={carPick,carsNow,set:(s,d)=>{settings=s;data=d;}};",ctx,{timeout:5000});
const t=ctx.__t;
const choices=[{id:"a",name:"ID.3"},{id:"b",name:"Tesla"}];
const d={settings:{},flow:{plug:true,ev:7000,cars:[{name:"Carport",power:3000,plug:true}]},
 cars:[{n:2,name:"Carport",car:{id:"guest",name:"Gæst",guest:true,manual:true,choices}}],engine:{cars:[]},carlist:[{id:"a",name:"ID.3",home:false},{id:"b",name:"Tesla",home:true}],
 ev:{soc_known:false,name:"Gæst",car:{id:"guest",name:"Gæst",guest:true,manual:false,choices}}};
t.set({settings:{}},d);
const pick=t.carPick("car",d.ev.car), cars=t.carsNow();
console.log(JSON.stringify({guestOpt:/<option value="guest" selected>Gæst<\/option>/.test(pick),carsSelected:/value="a" selected|value="b" selected/.test(pick),
 bays:cars.filter(c=>c.bay!=null).map(c=>({bay:c.bay,name:c.name,colour:c.colour??null})),
 parked:cars.filter(c=>c.bay==null).map(c=>c.name)}));
