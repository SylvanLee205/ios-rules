// Source: https://github.com/fmz200/wool_scripts/blob/HEAD/Scripts/ems.js
let obj = JSON.parse($response.body);
obj.info.moduleJson = JSON.stringify(JSON.parse(obj.info.moduleJson).filter(item => !item.moduleName.includes("广告")));
$done({body: JSON.stringify(obj)});