(() => {
  "use strict";
  const drafts = new Map();
  const titles = {
    text:["رسالة مؤهلة","الفاصل بالثواني",10,86400],
    voice:["الحضور الصوتي","كل كم ثانية",60,86400],
    streak:["نشاط متواصل","كل كم يوم",2,365],
    level:["كل مستوى جديد"], messages:["رسائل","عدد الرسائل",1,10000],
    minutes:["حضور صوتي","عدد الدقائق",1,1440], peers:["ردود على أعضاء مختلفين","عدد الأعضاء",1,100],
    complete:["إنجاز كل المهمات المفعّلة"]
  };
  const groups = {profile:"البروفايل والرانك",top:"التوب والمتصدرون",wallet:"الراتب والرصيد والعمل ومهماتي",bank:"البنك والتحويلات",shop:"رابط المتجر"};
  const node = (tag, cls, ...kids) => {
    const n = document.createElement(tag);
    n.className = cls;
    n.append(...kids);
    return n;
  };
  const grid = (...kids) => node("div","ac-grid",...kids);
  const note = t => node("p","ac-note",t);
  const label = (title, input) => node("label","ac-field",title,input);
  function field(o,k,title,min,max) {
    const input = node("input","");
    input.type = min === undefined ? "text" : "number";
    if (input.type === "number") { input.min=min; input.max=max; }
    else input.maxLength=240;
    input.required=true;
    input.value=o[k];
    input.oninput=()=>{o[k]=input.type==="number"?input.valueAsNumber:input.value;};
    return label(title,input);
  }
  function toggle(o,k,title) {
    const box=node("input","");
    box.type="checkbox"; box.checked=o[k];
    box.onchange=()=>{o[k]=box.checked;};
    return node("label","ac-check",box,title);
  }
  function picker(title, options, selected, boost=false) {
    const heading=node("summary",""), list=node("div","ac-list");
    const search=node("input","");
    search.type="search"; search.placeholder="بحث في "+title;
    const names=()=>Object.keys(options).filter(id=>boost ? id in selected : selected.includes(id)).map(id=>options[id]);
    function update(){
      const all=names();
      heading.textContent=title+" · "+(all.length ? all.slice(0,2).join("، ")+(all.length>2?" +"+(all.length-2):"") : "بدون تحديد");
    }
    for (const [id,name] of Object.entries(options)) {
      const box=node("input","");
      box.type="checkbox"; box.checked=boost?id in selected:selected.includes(id);
      const row=node("div","ac-item",node("label","ac-check",box,name));
      function scale(){
        row.querySelector(".ac-field")?.remove();
        if(boost && box.checked) row.append(field(selected,id,"النسبة %",100,500));
      }
      box.onchange=()=>{
        if(boost){ if(box.checked) selected[id]=150; else delete selected[id]; }
        else if(box.checked) selected.push(id);
        else selected.splice(selected.indexOf(id),1);
        scale(); update();
      };
      scale(); row.dataset.name=name.toLowerCase(); list.append(row);
    }
    search.oninput=e=>{
      e.stopPropagation();
      for(const row of list.children) row.hidden=!row.dataset.name.includes(search.value.trim().toLowerCase());
    };
    update();
    return node("details","ac-pick",heading,search,list);
  }

  window.aigonActivity=({api,writeApi,guild})=>{
    const root=node("div","ac-root","جارٍ تحميل التفاعل…");
    root.dir="rtl";
    const url="api/guild/"+guild.id+"/economy/activity";
    function render(data,notice=""){
      const {config:c,roles,channels,texts}=data;
      const form=node("form","ac-form"), stage=node("div","ac-stage");
      const summary=node("div","ac-stats", ...[[data.paid+" AG","دخل التفاعل"],[String(data.members),"أعضاء كسبوا اليوم"],[data.spent+" AG","مبيعات متجر آيغون"]].map(([n,t])=>node("div","ac-stat",node("strong","",n),t)));
      const section=(title,...kids)=>stage.append(node("section","ac-block",node("h3","",title),...kids));
      function rule(k){
        const r=c.rules[k], [title,unit,min,max]=titles[k];
        return node("div","ac-rule",toggle(r,"on",title),grid(...(unit?[field(r,"target",unit,min,max)]:[]),
          field(r,"low","أقل AG",0,1000000),field(r,"high","أعلى AG",0,1000000)));
      }
      const mode=node("select","");
      for(const [id,t] of Object.entries({guide:"توجيه للقناة",silent:"تجاهل",delete:"حذف الأمر النصي والتوجيه",forward:"إرسال البطاقة أو التوب في القناة"})){
        mode.add(new Option(t,id,false,id===c.mode));
      }
      mode.onchange=()=>{c.mode=mode.value;};
      const unified=node("select","");
      unified.add(new Option("بدون قناة موحّدة · استخدام إعدادات المجموعات",""));
      for(const [id,name] of Object.entries(texts))unified.add(new Option("# "+name,id));
      c.command_channel ??= "";
      if(c.command_channel && !(c.command_channel in texts))
        unified.add(new Option("قناة محذوفة · اختر بديلًا",c.command_channel));
      unified.value=c.command_channel;
      const split=node("div","ac-split",note("اختر قناة أو أكثر لكل مجموعة. المجموعة الفارغة تبقى على صلاحياتها الحالية."),
        grid(...Object.keys(groups).map(k=>picker(groups[k],texts,c.routes[k]))));
      split.hidden=!!c.command_channel;
      unified.onchange=()=>{c.command_channel=unified.value;split.hidden=!!unified.value;};
      section("قنوات الأوامر",label("قناة جميع أوامر الأعضاء",unified),
        note("اختيار قناة واحدة يطبّقها على كل أوامر الأعضاء الحالية والجديدة، بما فيها السلاش والاختصارات. تتوقف إعدادات المجموعات حتى تلغي الاختيار. أوامر الإدارة وأزرار اللوحات تبقى كما هي."),
        split,
        grid(label("خارج القنوات",mode),field(c,"ttl","ثواني ظهور التنبيه",1,60)),
        field(c,"hint","نص التنبيه · {member} للعضو و{channel} للقناة"),
        picker("رتب مستثناة من توجيه الأوامر",roles,c.bypass),
        toggle(c,"bare","اختصارات إضافية بدون بادئة مثل بروف مع منشن ورصيد"),
        note("التوجيه مرة كل 30 ثانية للعضو. الحذف يتطلب إدارة الرسائل. الإرسال يختار أول قناة متاحة للبروفايل والرانك والتوب فقط. باقي الأوامر تعرض توجيهًا."));
      section("مكافآت التفاعل",grid(toggle(c,"enabled","تفعيل صرف AG والمهمات"),field(c,"cap","السقف اليومي للعضو",1,10000000)),
        note("وحّد المبلغين لمكافأة ثابتة أو اختر نطاقًا عشوائيًا. السقف يشمل المضاعفات والمهمات ولا يشمل الراتب."),
        ...["text","voice","level","streak"].map(rule));
      section("المهمات اليومية",note("يعرض العضو تقدّمه بكتابة مهماتي. يُحتسب الرد المباشر على عضو مختلف، وتُصرف الجوائز تلقائيًا."),
        ...["messages","minutes","peers","complete"].map(rule));
      section("شروط الاحتساب",note("تُحسب الرسائل المختلفة بفاصل 8 ثوانٍ على الأقل. التكرار خلال دقيقتين والأوامر مستثناة. الصوت يحتاج عضوين مؤهلين خارج AFK."),
        grid(picker("احتساب هذه القنوات فقط",channels,c.include),picker("قنوات مستثناة",channels,c.exclude),picker("رتب لا تكسب",roles,c.ignored)),
        grid(toggle(c,"mute","استثناء المكتوم"),toggle(c,"deaf","استثناء من عطّل السمع")));
      section("وقت المضاعفة والرتب",note("الساعة بنظام 24 بتوقيت مكة. اختر مدة صفر للإيقاف. 200% تعني الضعف. تُضرب نسبة الوقت في أعلى نسبة رتبة فقط."),
        grid(field(c,"start","ساعة البداية",0,23),field(c,"hours","المدة بالساعات",0,24),field(c,"factor","نسبة الوقت %",100,500)),
        picker("مضاعفات الرتب",roles,c.boost,true));
      const status=node("span","",notice); status.setAttribute("role","status");
      const save=node("button","ac-save","حفظ الإعدادات"); save.type="submit";
      const reset=node("button","ac-reset","تحديث"); reset.type="button";
      reset.onclick=()=>{if(!drafts.has(guild.id)||confirm("تجاهل التغييرات غير المحفوظة؟")){drafts.delete(guild.id);load();}};
      form.append(stage,node("div","ac-actions",save,reset,status));
      form.oninput=form.onchange=()=>{drafts.set(guild.id,data);status.textContent="تغييرات غير محفوظة";};
      form.onsubmit=async e=>{
        e.preventDefault();
        if(save.disabled) return;
        stage.inert=true;save.disabled=reset.disabled=true;status.textContent="جارٍ الحفظ…";
        try{
          const response=await writeApi(url,{config:c,revision:data.revision});
          const result=await response.json();
          if(!response.ok)throw Error(result.message||"تعذّر الحفظ");
          drafts.delete(guild.id);
          render(result,result.warning||"تم الحفظ");
        }catch(err){ status.textContent=err.message; }
        finally{stage.inert=false;save.disabled=reset.disabled=false;}
      };
      root.replaceChildren(node("h2","","حركة اليوم"),note("التجديد عند منتصف الليل بتوقيت مكة"),summary,form);
    }
    async function load(){
      if(drafts.has(guild.id))return render(drafts.get(guild.id),"تغييرات غير محفوظة");
      try{
        const res=await api(url,{cache:"no-store"});
        if(res.status===403)return root.replaceChildren("هذه الإعدادات لمالك السيرفر.");
        if(!res.ok)throw Error();
        const data=await res.json();
        for(const [ids,available] of [[data.config.ignored,data.roles],[data.config.bypass,data.roles],
          [data.config.include,data.channels],[data.config.exclude,data.channels],
          ...Object.values(data.config.routes).map(a=>[a,data.texts])]){
          for(const id of ids) if(!(id in available))available[id]="محذوف · "+id;
        }
        for(const id of Object.keys(data.config.boost))if(!(id in data.roles))data.roles[id]="محذوف · "+id;
        render(data);
      }catch{
        const retry=node("button","ac-reset","إعادة المحاولة");retry.onclick=load;
        root.replaceChildren("تعذّر تحميل الإعدادات.",retry);
      }
    }
    const observer=new IntersectionObserver(entries=>{
      if(entries.some(e=>e.isIntersecting)){observer.disconnect();load();}
    });
    observer.observe(root);
    return root;
  };
})();
