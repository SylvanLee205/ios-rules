// Source: https://github.com/fmz200/wool_scripts/blob/HEAD/Scripts/yx.js
/**
 * 悠洗APP
 */

let obj = JSON.parse($response.body);
obj.data.topFunctionalArea.splice(5);
$done({body: JSON.stringify(obj)});
