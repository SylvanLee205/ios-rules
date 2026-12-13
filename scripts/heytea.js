// Source: https://github.com/fmz200/wool_scripts/blob/HEAD/Scripts/heytea.js
let obj=JSON.parse($response.body);
delete obj.data.ad ;
delete obj.data.brands ;
delete obj.data.info.infos ;
$done({body: JSON.stringify(obj)});
