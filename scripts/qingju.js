// Source: https://github.com/fmz200/wool_scripts/blob/HEAD/Scripts/qingju.js
let obj=JSON.parse($response.body);
delete obj.data.bannerInfoConfig ;
$done({body: JSON.stringify(obj)});
