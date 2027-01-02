const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
exports.verify = async browser => {
  const page = await browser.newPage({viewport:{width:390,height:844}});
  const file = name => path.join(__dirname,'..',name);
  const errors=[],writes=[];
  const data = {user:{id:'11',name:'ليون',username:'leon'},guild:{id:'99',name:'AIGES'},
    custom_upload:{enabled:true},studio:{records:{},popular:{}},
    items:[{item_id:1,name:'قافلة الذهب',slug:'folio-dunes',item_type:'card_template',
      owned:true,asset:'/api/profile-store/assets/1',metadata:{layout:'portrait'},style:{accent:'#edc373'}}]};
  page.on("pageerror",e=>errors.push(e.message));
  page.on("dialog",d=>d.accept());
  page.setDefaultTimeout(5000);
  await page.route("**/*",route=>{
    const url=new URL(route.request().url()).pathname;
    if(url==='/profile-store')return route.fulfill({path:file('dashboard/profile-store.html')});
    if(url==='/admin')return route.fulfill({contentType:'text/html',body:fs.readFileSync(file('dashboard/profile-store-admin.html'),'utf8').replace('data-guild-id=""','data-guild-id="99"')});
    if(url==='/static/profile-store-admin.js')return route.fulfill({path:file('dashboard/profile-store-admin.js')});
    if(url==='/profile-store/app.js'||url==='/profile-store/app.css')return route.fulfill({path:file('dashboard/profile-store.'+url.split('.').pop())});
    if(url.endsWith('/studio'))writes.push(route.request().postDataJSON());
    if(url.endsWith('/state')||url.endsWith('/profile-store')||url.endsWith('/studio'))return route.fulfill({json:data});
    return route.fulfill({path:file('assets/profile_templates/folio-dunes.webp')});
  });
  await page.goto('https://test.local/profile-store');
  await page.locator('#studio summary').click();
  await page.selectOption('#fs-size','mini');
  await page.selectOption('#fs-mode','manual');
  await page.fill('#fs-bio','عضو تجريبي');
  await page.click('#fs-preview');
  await page.locator('.fsCompare img').waitFor();
  await page.click('#fs-compare');
  await page.locator('.fsCompare img').nth(1).waitFor();
  await Promise.all([page.waitForResponse(r=>r.url().endsWith('/studio')),page.click('#fs-save')]);
  await page.waitForFunction(()=>document.querySelector('#fs-cost')?.textContent.length>0);
  assert.equal(writes[0].config.size,'mini');
  assert.equal(writes[0].config.bio,'عضو تجريبي');
  assert.ok(await page.locator('#studioPanel').evaluate(el=>el.scrollWidth<=el.clientWidth+2));
  await page.goto('https://test.local/admin');
  await page.click('[data-admin-tab=products]');
  await page.selectOption('#type','card_template');
  await page.click('[data-admin-tab=design]');
  await page.click('#folioRules summary');
  await page.fill('#rule-minimum','50');
  await page.locator('#rule-minimum').blur();
  await page.selectOption('#sampleStudioName',{label:'LEON'});
  assert.equal(await page.inputValue('#rule-minimum'),'50');
  assert.deepEqual(errors,[]);
  await page.close();
  console.log('PASS Folio member and admin studio');
};
