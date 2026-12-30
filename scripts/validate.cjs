// The npm package contains the Khronos glTF Validator compiled for Node.
const fs = require('node:fs');
const path = require('node:path');
const validator = require('../build/validate/node_modules/gltf-validator');
const budgets = require('../examples/budgets.json');
async function validate() {
  const result = {};
  for (const dir of ['dense','game']) {
    for (const name of Object.keys(budgets)) {
      const uri = dir + '/' + name + '.glb';
      const file = path.join(__dirname,'../build/check',uri);
      const {issues} = await validator.validateBytes(fs.readFileSync(file), {uri,maxIssues:0});
      result[uri] = {errors:issues.numErrors,warnings:issues.numWarnings};
      if (issues.numErrors) {
        console.error(uri,issues.messages.filter(i=>i.severity===0).slice(0,10));
        process.exitCode=1;
      }
    }
  }
  const report={validator:validator.version(), assets:result};
  fs.writeFileSync(path.join(__dirname,'../build/check/validator.json'),JSON.stringify(report,null,2)+'\n');
  console.log('Khronos',validator.version(),Object.keys(result).length,'assets',Object.values(result).reduce((a,b)=>a+b.errors,0),'errors');
}
validate().catch(e=>{console.error(e);process.exitCode=1});
