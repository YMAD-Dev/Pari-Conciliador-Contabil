const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const os=require('node:os');
const {spawnSync}=require('node:child_process');
const {_electron:electron,expect}=require('@playwright/test');
const core=path.resolve(__dirname,'../../..');const release=path.resolve(process.argv[2]);

(async()=>{
  const scratch=await fs.mkdtemp(path.join(os.tmpdir(),'pari-repository-e2e-fiscal-'));const local=path.join(scratch,'LocalAppData');let app;
  try {
    for(const [script,args] of [['seed_repository_e2e.py',[path.join(local,'Pari/Studio/Database')]],['seed_fiscal_e2e.py',[scratch]]]){
      const result=spawnSync('python',[path.join(core,'tests',script),...args],{cwd:core,encoding:'utf8',windowsHide:true,env:{...process.env,PYTHONPATH:core,PYTHONIOENCODING:'utf-8'}});assert.equal(result.status,0,'Falha ao preparar fixture sintética.');
    }
    const systemRoot=process.env.SystemRoot||'C:\\Windows';
    app=await electron.launch({executablePath:path.join(release,'Pari-win32-x64/Pari.exe'),env:{...process.env,LOCALAPPDATA:local,PARI_TEST_HIDDEN:'1',PATH:systemRoot+';'+path.join(systemRoot,'System32')}});
    const page=await app.firstWindow();
    await page.getByRole('button',{name:'Documentos fiscais',exact:true}).click();
    await page.getByLabel('Empresa da consulta fiscal').selectOption('42');
    const status=await page.evaluate(()=>window.pari.invoke('fiscal.status'));assert.equal(status.ok,true);assert.equal(status.data.runtime_available,true);
    for(const operation of ['fiscal.collect','fiscal.run','fiscal.reprocess','fiscal.company','fiscal.document.file'])assert.equal((await page.evaluate(op=>window.pari.invoke(op,{}),operation)).ok,false);
    await page.getByRole('button',{name:'Vincular certificado A1'}).click();
    await page.getByRole('checkbox',{name:'Buscar a senha do certificado em uma planilha'}).check();
    await page.getByLabel('Senha de abertura da planilha (se houver)').fill('synthetic-known-workbook-password');
    await app.evaluate(({dialog},files)=>{let index=0;dialog.showOpenDialog=async()=>({canceled:false,filePaths:[files[index++]]});},[path.join(scratch,'synthetic.pfx'),path.join(scratch,'passwords.xlsx')]);
    await page.getByRole('button',{name:'Selecionar e validar certificado'}).click();
    await expect(page.getByText(/Certificado válido até/)).toBeVisible({timeout:30000});
    const vaultFile=path.join(local,'Pari/Studio/Vault/credentials.encrypted.json');
    const vault=await fs.readFile(vaultFile,'utf8');assert.equal(vault.includes('synthetic-certificate-password'),false);assert.equal(vault.includes('synthetic-known-workbook-password'),false);
    await app.evaluate(({app})=>{
      const load=process.mainModule.require.bind(process.mainModule);const path=load('node:path');const fs=load('node:fs/promises');const {randomUUID,createHash}=load('node:crypto');
      const {FiscalHost}=load(path.join(app.getAppPath(),'desktop/fiscal.cjs'));
      FiscalHost.prototype.collect=async function(payload){
        if(payload.tax_id!=='04252011000110')throw Error('SYNTHETIC_SCOPE_ONLY');
        const xml='<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe Id="NFe'+'35'+'1'.repeat(42)+'"><ide><dhEmi>'+new Date().toISOString()+'</dhEmi></ide><emit><CNPJ>11111111000191</CNPJ></emit><dest><CNPJ>22222222000191</CNPJ></dest><autXML><CNPJ>04252011000110</CNPJ></autXML><total><ICMSTot><vNF>123.45</vNF></ICMSTot></total></infNFe></NFe></nfeProc>';
        const content=Buffer.from(JSON.stringify({status:'138',last_nsu:'000000000000001',max_nsu:'000000000000001',documents:[{nsu:'000000000000001',schema:'procNFe_v4.00.xsd',xml}]}));
        const id=randomUUID();await fs.mkdir(path.join(this.directory,'FiscalIncoming'),{recursive:true});await fs.writeFile(path.join(this.directory,'FiscalIncoming',id+'.json'),content,{flag:'wx'});
        return {id,sha256:createHash('sha256').update(content).digest('hex'),size:content.length};
      };
    });
    await page.getByRole('checkbox',{name:'Tenho autorização para consultar os documentos fiscais desta empresa na SEFAZ.'}).check();
    await page.getByRole('button',{name:'Consultar próximo lote'}).click();
    await expect(page.getByRole('cell',{name:'Documento de terceiros',exact:true})).toBeVisible({timeout:30000});
    await expect(page.getByText('Cobertura do período: ainda não comprovada.',{exact:false})).toBeVisible();
    const target=path.join(scratch,'exported.xml');await app.evaluate(({dialog},target)=>{dialog.showSaveDialog=async()=>({canceled:false,filePath:target});},target);
    await page.getByRole('button',{name:'Exportar XML',exact:true}).click();await expect(page.getByText('Cópia do XML exportada.')).toBeVisible();
    assert.ok((await fs.readFile(target,'utf8')).includes('123.45'));
    await page.getByRole('button',{name:'Revogar certificado'}).click();
    await expect(page.getByRole('button',{name:'Consultar próximo lote'})).toBeDisabled();
    const final=await page.evaluate(()=>window.pari.invoke('fiscal.status'));assert.equal(final.data.bindings.some(b=>b.available),false);
    await page.getByRole('heading',{name:'Documentos fiscais',exact:true}).scrollIntoViewIfNeeded();
    await app.evaluate(({BrowserWindow})=>{const window=BrowserWindow.getAllWindows()[0];window.show();window.focus();});
    await page.screenshot({path:path.join(scratch,'fiscal-desktop.png'),fullPage:false});
    console.log(JSON.stringify({status:'PASS',scope:'synthetic-only',real_sefaz_called:false,real_pkcs12_and_encrypted_workbook:true,packaged_without_python_or_php_on_path:true,native_vault:true,queue_worker:true,xml_export:true,revocation:true,scratch}));
  }finally{if(app)await app.close();}
})().catch(error=>{console.error('FISCAL_PORTABLE_VALIDATION_FAILED');console.error(error.stack);process.exitCode=1;});
