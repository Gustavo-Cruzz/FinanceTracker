import {test,expect} from '@playwright/test';
import {readFileSync,mkdirSync} from 'node:fs';
import {resolve} from 'node:path';
const settings=Object.fromEntries(readFileSync(resolve(__dirname,'../../.qa.env'),'utf8').split('\n').filter(l=>l.includes('=')).map(l=>{const index=l.indexOf('=');return [l.slice(0,index),l.slice(index+1)];}));
const shots=resolve(__dirname,'../../docs/qa/screenshots');mkdirSync(shots,{recursive:true});
const tabs=['Visão geral','Carteira','Aportes','Empresas','Administração'];
async function login(page:import('@playwright/test').Page){await page.goto('/');await page.getByLabel('Usuário',{exact:true}).fill(settings.APP_USER);await page.getByLabel('Senha',{exact:true}).fill(settings.APP_PASSWORD);await page.getByRole('button',{name:'Entrar na carteira'}).click();await expect(page.getByRole('heading',{name:'Visão geral',exact:true})).toBeVisible();}
for(const viewport of [{name:'desktop',width:1440,height:1000},{name:'mobile',width:390,height:844}]){
 test(`@empty five empty screens ${viewport.name}`,async({page})=>{
  await page.setViewportSize(viewport);await login(page);
  for(const [index,tab] of tabs.entries()){
   await page.getByRole('button',{name:tab,exact:true}).click();await expect(page.getByRole('heading',{name:tab,exact:true})).toBeVisible();
   if(tab==='Administração')await expect(page.getByRole('heading',{name:'Sincronização diária'})).toBeVisible();
   await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+2)).toBeTruthy();
   await page.screenshot({path:resolve(shots,`empty-${viewport.name}-${index}.png`),fullPage:true});
  }
  await page.getByRole('button',{name:'Sair',exact:true}).click();await expect(page.getByLabel('Senha',{exact:true})).toBeVisible();
 });
 test(`@populated five populated screens ${viewport.name}`,async({page})=>{
  const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
  await page.setViewportSize(viewport);await login(page);
  for(const [index,tab] of tabs.entries()){
   await page.getByRole('button',{name:tab,exact:true}).click();await expect(page.getByRole('heading',{name:tab,exact:true})).toBeVisible();
   if(tab==='Visão geral')await expect(page.getByRole('cell',{name:/PETR4/}).first()).toBeVisible();
   if(tab==='Empresas'){await expect(page.getByRole('heading',{name:'Indicadores fundamentalistas'})).toBeVisible();await page.getByRole('tab',{name:'Balanços e dados'}).click();await expect(page.getByRole('heading',{name:'Balanços publicados'})).toBeVisible();await page.getByRole('tab',{name:'Saúde financeira'}).click();await expect(page.locator('.score-number')).not.toHaveText('—');await expect(page.getByRole('heading',{name:'Comparação com o setor'})).toBeVisible();}
   if(tab==='Administração'){await expect(page.getByRole('heading',{name:'Backups e integridade'})).toBeVisible();}
   await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+2)).toBeTruthy();
   await page.screenshot({path:resolve(shots,`populated-${viewport.name}-${index}.png`),fullPage:true});
  }
  expect(errors).toEqual([]);
 });
}
test('@populated CRUD and exact investment preview',async({page})=>{
 await login(page);await page.getByRole('button',{name:'Carteira',exact:true}).click();
 await page.getByLabel('Ativo',{exact:true}).fill('PETR3');await page.getByLabel('Quantidade',{exact:true}).fill('100');await page.getByLabel('Preço médio (R$)',{exact:true}).fill('32,50');
 await expect(page.locator('.investment-preview')).toContainText('R$ 3.250,00');await page.getByRole('button',{name:'Adicionar',exact:true}).click();
 const row=page.getByRole('row').filter({hasText:'PETR3'});await expect(row).toBeVisible({timeout:90000});await row.getByRole('button',{name:'Editar',exact:true}).click();
 await page.getByLabel('Quantidade',{exact:true}).fill('101');await page.getByRole('button',{name:'Salvar alterações',exact:true}).click();await expect(row.getByRole('cell',{name:'101',exact:true})).toBeVisible();
 page.once('dialog',dialog=>dialog.accept());await row.getByRole('button',{name:'Excluir',exact:true}).click();await expect(row).toHaveCount(0);
});
test('@populated invalid login, session survives reload and persisted rule version',async({page})=>{
 await page.goto('/');await page.getByLabel('Usuário',{exact:true}).fill(settings.APP_USER);await page.getByLabel('Senha',{exact:true}).fill('deliberately-wrong');await page.getByRole('button',{name:'Entrar na carteira'}).click();await expect(page.getByRole('alert').filter({hasText:'Credenciais inválidas'})).toContainText('Credenciais inválidas');
 await page.getByLabel('Senha',{exact:true}).fill(settings.APP_PASSWORD);await page.getByRole('button',{name:'Entrar na carteira'}).click();await page.getByRole('button',{name:'Administração',exact:true}).click();
 await page.reload();await expect(page.getByRole('heading',{name:'Administração',exact:true})).toBeVisible();
 await page.getByText('Pesos da nota de saúde (avançado)').click();
 const version='qa-ui-'+Date.now();await page.getByLabel('Nome da nova versão',{exact:true}).fill(version);await page.getByRole('button',{name:'Publicar nova versão',exact:true}).click();await expect(page.getByRole('status').filter({hasText:'Nova versão publicada'})).toBeVisible();
 await page.getByRole('button',{name:'Empresas',exact:true}).click();await page.getByRole('tab',{name:'Saúde financeira'}).click();await page.getByRole('button',{name:'Recalcular agora'}).click();
 await page.getByText('Detalhes técnicos e auditoria').click();await expect(page.getByText(version,{exact:false}).first()).toBeVisible({timeout:30000});
});
test('@populated manual Bazin target persists and can be removed',async({page})=>{
 await login(page);await page.getByRole('button',{name:'Empresas',exact:true}).click();
 const panel=page.locator('.fair-prices');await expect(panel).toBeVisible();await panel.getByRole('button',{name:/Informar preço teto|Editar preço teto/}).click();
 await page.getByLabel('Preço teto (R$)').fill('12,34');await page.getByRole('button',{name:'Salvar',exact:true}).click();
 await expect(panel.getByRole('status')).toContainText('salvo');await expect(panel).toContainText('R$ 12,34');
 await page.getByRole('button',{name:'Visão geral',exact:true}).click();await page.getByRole('button',{name:'Empresas',exact:true}).click();
 await expect(panel).toContainText('R$ 12,34');await panel.getByRole('button',{name:'Editar preço teto'}).click();await page.getByLabel('Preço teto (R$)').fill('13.45');await page.getByRole('button',{name:'Salvar',exact:true}).click();await expect(panel).toContainText('R$ 13,45');
 await panel.getByRole('button',{name:'Usar valor automático'}).click();await expect(panel.getByRole('status')).toContainText('removido');await expect(panel).not.toContainText('R$ 13,45');
});
