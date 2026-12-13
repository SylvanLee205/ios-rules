// Source: https://github.com/fmz200/wool_scripts/blob/HEAD/Scripts/watsons.js
let obj = JSON.parse($response.body);
delete obj.data;
$done({body: JSON.stringify(obj)});