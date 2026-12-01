import {test,expect} from '@playwright/test';
import {readFileSync,mkdirSync} from 'node:fs';
import {resolve} from 'node:path';
const settings=Object.fromEntries(readFileSync(resolve(__dirname,'../../.qa.env'),'utf8').split('\n').filter(l=>l.includes('=')).map(l=>{const index=l.indexOf('=');return [l.slice(0,index),l.slice(index+1)];}));
const shots=resolve(__dirname,'../../docs/qa/screenshots');mkdirSync(shots,{recursive:true});
const tabs=['Dashboard','Minha carteira','Detalhes da empresa','Saúde financeira','Administração'];
async function login(page:import('@playwright/test').Page){await page.goto('/');await page.getByLabel('Usuário',{exact:true}).fill(settings.APP_USER);await page.getByLabel('Senha',{exact:true}).fill(settings.APP_PASSWORD);await page.getByRole('button',{name:'Entrar na carteira'}).click();await expect(page.getByRole('heading',{name:'Dashboard',exact:true})).toBeVisible();}
for(const viewport of [{name:'desktop',width:1440,height:1000},{name:'mobile',width:390,height:844}]){
 test(`@empty five empty screens ${viewport.name}`,async({page})=>{
  await page.setViewportSize(viewport);await login(page);
  for(const [index,tab] of tabs.entries()){
   await page.getByRole('button',{name:tab,exact:true}).click();await expect(page.getByRole('heading',{name:tab,exact:true})).toBeVisible();
   if(tab==='Administração')await expect(page.getByRole('heading',{name:'Regras de saúde financeira'})).toBeVisible();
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
   if(tab==='Dashboard')await expect(page.getByRole('cell',{name:'PETR4',exact:false}).first()).toBeVisible();
   if(tab==='Detalhes da empresa'){await expect(page.getByRole('heading',{name:'Indicadores fundamentalistas'})).toBeVisible();await expect(page.getByRole('heading',{name:/Indicadores ·/})).toBeVisible();await expect(page.getByRole('heading',{name:'Balanços e retificações'})).toBeVisible();}
   if(tab==='Saúde financeira'){await expect(page.locator('.score-number')).not.toHaveText('Não avaliado');await expect(page.getByRole('heading',{name:'Comparação setorial CVM'})).toBeVisible();await expect(page.getByText('Mediana dos pares',{exact:true})).toBeVisible();await page.getByRole('button',{name:'Ver amostra',exact:true}).first().click();await page.getByRole('button',{name:'Ver contas utilizadas'}).first().click();await expect(page.getByRole('heading',{name:/Memória de cálculo:/})).toBeVisible();}
   if(tab==='Administração'){await expect(page.getByText(/^Versão atual:/).first()).toBeVisible();await expect(page.getByRole('heading',{name:'Backups cifrados'})).toBeVisible();}
   await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+2)).toBeTruthy();
   await page.screenshot({path:resolve(shots,`populated-${viewport.name}-${index}.png`),fullPage:true});
  }
  expect(errors).toEqual([]);
 });
}
test('@populated CRUD and exact investment preview',async({page})=>{
 await login(page);await page.getByRole('button',{name:'Minha carteira',exact:true}).click();
 await page.getByLabel('Ativo',{exact:true}).fill('PETR3');await page.getByLabel('Quantidade',{exact:true}).fill('100');await page.getByLabel('Preço médio (R$)',{exact:true}).fill('32.50');
 await expect(page.locator('.investment-preview')).toContainText('R$ 3.250,00');await page.getByRole('button',{name:'Salvar posição',exact:true}).click();
 const row=page.getByRole('row').filter({hasText:'PETR3'});await expect(row).toBeVisible();await row.getByRole('button',{name:'Editar',exact:true}).click();
 await page.getByLabel('Quantidade',{exact:true}).fill('101');await page.getByRole('button',{name:'Salvar posição',exact:true}).click();await expect(row.getByRole('cell',{name:'101',exact:true})).toBeVisible();
 page.once('dialog',dialog=>dialog.accept());await row.getByRole('button',{name:'Excluir',exact:true}).click();await expect(row).toHaveCount(0);
});
test('@populated invalid login and persisted rule version',async({page})=>{
 await page.goto('/');await page.getByLabel('Usuário',{exact:true}).fill(settings.APP_USER);await page.getByLabel('Senha',{exact:true}).fill('deliberately-wrong');await page.getByRole('button',{name:'Entrar na carteira'}).click();await expect(page.getByRole('alert').filter({hasText:'Credenciais inválidas'})).toContainText('Credenciais inválidas');
 await page.getByLabel('Senha',{exact:true}).fill(settings.APP_PASSWORD);await page.getByRole('button',{name:'Entrar na carteira'}).click();await page.getByRole('button',{name:'Administração',exact:true}).click();
 const version='qa-ui-'+Date.now();await page.getByLabel('Identificador da nova versão',{exact:true}).fill(version);await page.getByRole('button',{name:'Publicar nova versão',exact:true}).click();await expect(page.getByRole('status')).toContainText('Nova versão publicada');
 await page.getByRole('button',{name:'Saúde financeira',exact:true}).click();await page.getByRole('button',{name:'Recalcular com dados locais'}).click();await expect(page.getByText('Modelo: '+version,{exact:true})).toBeVisible({timeout:30000});
});
test('@populated manual Bazin target persists and can be removed',async({page})=>{
 await login(page);await page.getByRole('button',{name:'Detalhes da empresa',exact:true}).click();
 const panel=page.locator('.bazin-panel');await expect(panel).toBeVisible();await panel.getByRole('button',{name:'Informar valor'}).click();
 await page.getByLabel('Preço teto de Bazin (R$)').fill('12.34');await page.getByRole('button',{name:'Salvar preço teto'}).click();
 await expect(panel.getByRole('status')).toContainText('salvo');await expect(panel).toContainText('R$ 12,34');
 await page.getByRole('button',{name:'Dashboard',exact:true}).click();await page.getByRole('button',{name:'Detalhes da empresa',exact:true}).click();
 await expect(panel).toContainText('R$ 12,34');await panel.getByRole('button',{name:'Editar valor'}).click();await page.getByLabel('Preço teto de Bazin (R$)').fill('13.45');await page.getByRole('button',{name:'Salvar preço teto'}).click();await expect(panel).toContainText('R$ 13,45');
 await panel.getByRole('button',{name:'Remover valor manual'}).click();await expect(panel.getByRole('status')).toContainText('removido');await expect(panel).not.toContainText('R$ 13,45');
});
