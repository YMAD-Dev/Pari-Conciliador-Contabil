import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { cp, copyFile, mkdir, readFile, stat, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { packager } from '@electron/packager';

const studio = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const core = path.resolve(studio, '../..');
const python = process.env.PARI_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const stamp = new Date().toISOString().replace(/[-:.]/g, '').replace('Z', 'Z');
const release = path.join(path.resolve(process.env.PARI_ARTIFACTS_DIR || path.join(core,'artifacts')), `portable-${stamp}`);
const engineDist = path.join(release, 'engine-build');
const engineWork = path.join(release, 'engine-work');
const fiscalRuntime=process.env.PARI_FISCAL_PHP?path.dirname(path.resolve(process.env.PARI_FISCAL_PHP)):path.join(core,'private-runtime','php');
await stat(path.join(fiscalRuntime,'php.exe')).catch(()=>{throw new Error('Prepare o worker fiscal com python tools/setup_fiscal_runtime.py antes de empacotar.');});
await stat(path.join(core,'workers','fiscal','vendor','autoload.php'));

execFileSync(python, ['-m', 'PyInstaller', '--version'], { cwd: core, stdio: 'inherit', windowsHide: true });
await mkdir(path.dirname(release), { recursive: true });
await mkdir(release, { recursive: false });
execFileSync(python, ['-m', 'PyInstaller', '--clean', '--noconfirm', '--onefile', '--name', 'pari-engine',
  '--collect-submodules','msoffcrypto',
  '--collect-data','pari_core',
  '--distpath', engineDist, '--workpath', engineWork, '--specpath', release, '--paths', core,
  path.join(studio, 'tools', 'engine_entry.py')], { cwd: core, stdio: 'inherit', windowsHide: true });

const [application] = await packager({
  dir: studio, out: release, name: 'Pari', platform: 'win32', arch: 'x64', asar: true,
  overwrite: false, prune: true, appVersion: '0.1.0',
  ignore: [ /test-results/, /playwright-report/, /tools/, /tests/, /vite\.config\.ts$/, /playwright\.config\.ts$/],
});
const engineDirectory = path.join(application, 'resources', 'engine');
await mkdir(engineDirectory, { recursive: false });
const engine = path.join(engineDist, 'pari-engine.exe');
const bundledEngine = path.join(engineDirectory, 'pari-engine.exe');
await copyFile(engine, bundledEngine);
await cp(path.join(core,'docs','third-party'),path.join(application,'resources','third-party'),{recursive:true,force:false,errorOnExist:true});
const fiscalDirectory=path.join(application,'resources','fiscal');
await mkdir(fiscalDirectory);
await cp(fiscalRuntime,path.join(fiscalDirectory,'php'),{recursive:true,force:false,errorOnExist:true});
await cp(path.join(core,'workers','fiscal'),path.join(fiscalDirectory,'worker'),{recursive:true,force:false,errorOnExist:true});

async function sha256(file) {
  return createHash('sha256').update(await readFile(file)).digest('hex');
}
const executable = path.join(application, 'Pari.exe');
const metadata = {
  product: 'Pari', version: '0.1.0', platform: 'win32-x64', portableDirectory: path.basename(application),
  applicationExecutable: path.basename(executable), engineExecutable: 'resources/engine/pari-engine.exe',
  pythonRequiredOnTarget: false, nodeRequiredOnTarget: false, thirdPartyConnectorsExecuted: false,
  fiscalWorkerBundled:true,phpRequiredOnTarget:false,
  files: [executable, bundledEngine].map(async file => ({ path: path.relative(release, file).replaceAll('\\', '/'), bytes: (await stat(file)).size, sha256: await sha256(file) })),
  createdAt: new Date().toISOString(),
};
metadata.files = await Promise.all(metadata.files);
await writeFile(path.join(release, 'portable-manifest.json'), `${JSON.stringify(metadata, null, 2)}\n`, { flag: 'wx', encoding: 'utf8' });
console.log(`PORTABLE_RELEASE=${release}`);
