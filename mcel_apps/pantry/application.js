"use strict";
// Pantry: generic MCEL app. Operations first, layout mapped through
// tools/mcel_pantry_layout_oracle.py. Meaning only; runtime owns presentation.
const mcel=require('@mcel/app');
module.exports=mcel.defineApp({id:'pantry',title:'Pantry'},dsl=>{
 const text=dsl.field.text(), integer=dsl.field.integer(), bool=dsl.field.boolean();
 const item=dsl.field.record({id:text,title:text,detail:text,value:text,
   quantity:integer,unit:text,expires:text,lowStock:bool});
 const items=dsl.field.list(item,{key:'id'});
 const view=dsl.state.rendererLocal('view',
   text.oneOf(['inventory','shopping','expiring','settings']),{initial:'inventory'});
 const switchView=dsl.intent.selectView('switch-workspace',view);
 const inventory=dsl.state.derived('inventory',items,{initial:[]});
 const shopping=dsl.state.derived('shopping',items,{initial:[]});
 const expiring=dsl.state.derived('expiring',items,{initial:[]});
 const result=dsl.state.derived('results',items,{initial:[]});

 // Operations: list, add, adjust quantity, mark used up, build shopping
 // list from low stock, check expiry. Reads never mutate; writes are
 // consequential and receipted.
 const read=dsl.capability.external('pantry-store',
   {risk:'external-read',description:'Read pantry inventory, low-stock shopping list, and expiring items.'});
 const listFields={location:text,query:text.optional()};
 read.operation('list-items','listPantryItems',{inputs:listFields,result:items});
 read.operation('shopping-list','pantryShoppingList',{inputs:listFields,result:items});
 read.operation('expiring','pantryExpiringItems',{inputs:{withinDays:text},result:items});

 const write=dsl.capability.external('pantry-edit',
   {risk:'consequential',description:'Add items, adjust quantities, mark used up. Every change receipted; quantities are integers, never floats.'});
 const addFields={name:text,quantity:text,unit:text,location:text,expires:text};
 write.operation('add-item','addPantryItem',{inputs:addFields,result:items,risk:'consequential'});
 const adjustFields={itemId:text,delta:text};
 write.operation('adjust','adjustPantryQuantity',{inputs:adjustFields,result:items,risk:'consequential'});
 const settingsFields={lowStockThreshold:text,expiryWarningDays:text,defaultLocation:text};
 write.operation('settings','updatePantrySettings',{inputs:settingsFields,result:items,risk:'consequential'});

 const listItems=dsl.intent.capabilityRequest('list-items',read,{operation:'list-items',inputs:listFields,resultTo:inventory});
 const shoppingList=dsl.intent.capabilityRequest('shopping-list',read,{operation:'shopping-list',inputs:listFields,resultTo:shopping});
 const expiringItems=dsl.intent.capabilityRequest('expiring-items',read,{operation:'expiring',inputs:{withinDays:text},resultTo:expiring});
 const addItem=dsl.intent.capabilityRequest('add-item',write,{operation:'add-item',inputs:addFields,resultTo:result});
 const adjust=dsl.intent.capabilityRequest('adjust-quantity',write,{operation:'adjust',inputs:adjustFields,resultTo:result});
 const settings=dsl.intent.capabilityRequest('update-settings',write,{operation:'settings',inputs:settingsFields,resultTo:result,confirmationRequired:false});

 const collection=(name,state)=>dsl.surface.collection(name,{state,key:'id',fields:['title','detail','value']});
 const surface=dsl.surface.bindHtml('application',{bindings:{
  views:[dsl.surface.action('choose-workspace',{intent:switchView})],
  inventory:[dsl.surface.form('inventory-query',{fields:listFields,defaults:{location:'pantry',query:''},intent:listItems}),collection('inventory-list',inventory)],
  shopping:[dsl.surface.form('shopping-query',{fields:listFields,defaults:{location:'pantry',query:''},intent:shoppingList}),collection('shopping-list',shopping)],
  expiring:[dsl.surface.form('expiring-query',{fields:{withinDays:text},defaults:{withinDays:'7'},intent:expiringItems}),collection('expiring-list',expiring)],
  add:[dsl.surface.form('add-form',{fields:addFields,defaults:{name:'',quantity:'1',unit:'count',location:'pantry',expires:''},intent:addItem,submitLabel:'Add item'})],
  adjust:[dsl.surface.form('adjust-form',{fields:adjustFields,defaults:{itemId:'',delta:'0'},intent:adjust,submitLabel:'Adjust quantity'})],
  settings:[dsl.surface.form('settings-form',{fields:settingsFields,defaults:{lowStockThreshold:'2',expiryWarningDays:'7',defaultLocation:'pantry'},intent:settings,submitLabel:'Apply settings'})],
  results:[collection('operation-results',result)],
  status:[dsl.surface.receipt('receipts',{})]
 }});
 return {states:[view,inventory,shopping,expiring,result],
   capabilities:[read,write],
   intents:[switchView,listItems,shoppingList,expiringItems,addItem,adjust,settings],
   surfaces:[surface]};
});
