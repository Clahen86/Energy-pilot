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
const ctxp=new Proxy(ctx,{has:()=>true,get:(t,k)=>k in t?t[k]:(k in globalThis?globalThis[k]:any())});vm.createContext(ctx);
try{vm.runInContext(js+"\n;globalThis.__t={settingsView,priceMode,gotoOf,learnCard:typeof learnCard!=='undefined'?learnCard:null,set:(s,d)=>{settings=s;data=d;}};",ctx,{timeout:5000});}catch(e){console.log("LOAD ERR",e.message);}
const t=ctx.__t; if(!t){console.log("no handle");process.exit(1)}
const base=(o={})=>({settings:{roles:{},curtail:{},...o.v},roles:{pv_power:null,other_power:null,solar_today:null,solar_tomorrow:null,battery_soc:null,battery_power:null,battery_plan:null,battery_temp:null,battery_cabinet_temp:null,grid_power:"sensor.grid",house_power:null,house_forecast:null,extra_load:null,extra_load_power:null,away_calendar:null,ev_power:null,ev_plug:null,ev_session:null,ev_soc:null,ev_manual:null,ev_ready:null,ev_cap:null,price:"sensor.p",sell_price:null,generator_switch:null,generator_running:null,...o.r},
 candidates:{},sources:{},country:o.c||"DK",zones:[],all_sensors:[],curtail:{candidates:[]},...o.s});
const cases={
 nothing:[base(),{flow:{has:{}}}],
 battOnlyPower:[base({r:{battery_power:"sensor.bp"}}),{flow:{has:{battery:true}}}],
 battPickedGone:[base({v:{roles:{battery_soc:"sensor.gone"}}}),{flow:{has:{}}}],
 carGone:[base({v:{roles:{ev_power:"sensor.evgone"}}}),{flow:{has:{}}}],
 sunSE:[base({r:{pv_power:"sensor.pv"},c:"SE"}),{flow:{has:{pv:true}}}],
 dkPtSet:[base({v:{power_tariff_price:50}}),{flow:{has:{}}}],
 curtailOnNoSun:[base({v:{curtail:{on:true}}}),{flow:{has:{}}}],
};
const S0=(v,r,o)=>{t.set(base({v,r:{price:null,...r},...o}),{flow:{has:{}}});return t.priceMode({roles:{},...v});};
const Z={s:{zones:["DK1"]}};
const modes={sensor:S0({}, {price:"sensor.p"}),spot:S0({price_source:"spot"},{},Z),deal:S0({price_source:"deal"},{},Z),auto:S0({},{},Z),dk:S0({sl_buy:"1"},{price:"sensor.p"},Z),
 tou:S0({price_source:"tou"},{price:"sensor.p"}),touAuto:S0({tou:{flat:1}},{},{c:"NZ"}),none:S0({},{},{c:"NZ"}),offer:S0({tariff_current:"a"},{},{c:"AU"}),gone:S0({roles:{price:"sensor.gone"}},{},Z)};
const gotos=Object.fromEntries([["no_soc"],["sell_high"],["ev_power_other"],["balance_off"],["solar"],["role_unfit",{role:"sell_price"}],["role_unfit",{role:"ev_plug"}]].map(([key,vals])=>[key+(vals?":"+vals.role:""),t.gotoOf({key,vals,goto:"roles"})]));
cases.carFound=[base({r:{ev_power:"sensor.ev",ev_session:"sensor.sess"}}),{flow:{has:{ev:true}}}];
const out={};
for(const[n,[st,d]] of Object.entries(cases)){t.set(st,d);const h=t.settingsView();const has=(re)=>re.test(h);
 out[n]={batt:has(/data-num="battery_kwh"|battery_min_soc/),car:has(/data-num="charger_kw"|ev_battery_kwh/),panels:has(/data-panels/),
  curtail:has(/data-cur-on/),pt:has(/data-num="power_tariff_price"/),evPowerOpen:/data-role="ev_power"/.test(h.split('<details class="moreroles">')[0]+h.replace(/<details class="moreroles">[\s\S]*?<\/details>/g,"")),
  evSessionFolded:/<details class="moreroles">(?:(?!<\/details>)[\s\S])*data-role="ev_session"/.test(h),evSessionShown:/data-role="ev_session"|ev_session/.test(h)};}
out.modes=modes;out.gotos=gotos;
console.log(JSON.stringify(out));
