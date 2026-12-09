// 하위 프로세스가 제한된 환경을 위한 Vite/Rollup 빌드 경로입니다.
import ts from 'typescript';
import {build} from 'vite';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const reactDomRequire=createRequire(require.resolve('react-dom/package.json'));
await build({configFile:false,esbuild:false,resolve:{preserveSymlinks:true,alias:{scheduler:reactDomRequire.resolve('scheduler')}},plugins:[{
  name:'typescript-portable', enforce:'pre',
  transform(code,id){
    if(/\.js$/.test(id)) return {code:code.replaceAll('process.env.NODE_ENV', '"production"'),map:null};
    if(!/\.tsx?$/.test(id)) return;
    return {code:ts.transpileModule(code,{fileName:id,compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext,jsx:ts.JsxEmit.ReactJSX}}).outputText,map:null};
  }
}],build:{minify:false}});
