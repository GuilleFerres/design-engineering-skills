import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { Card } from "@/components/ui/card";
import { customers, currency, type Customer } from "./data";
type Column = keyof Customer;
const columns:Column[]=["id","name","email","status","volume"];
const labels:Record<Column,string>={id:"ID",name:"Cliente",email:"Correo",status:"Estado",volume:"Volumen"};
const historical=new URLSearchParams(location.search).get("revision")==="before";
export function App(){
 const [page,setPage]=useState("dashboard"),[dark,setDark]=useState(false),[closed,setClosed]=useState(false);
 const [query,setQuery]=useState(""),[status,setStatus]=useState("all"),[visible,setVisible]=useState(columns),[selected,setSelected]=useState<string[]>([]);
 const [role,setRole]=useState("viewer"),[scenario,setScenario]=useState("normal"),[message,setMessage]=useState("");
 const [name,setName]=useState(""),[email,setEmail]=useState(""),[error,setError]=useState("");
 const filtered=customers.filter(c=>c.name.toLowerCase().includes(query.toLowerCase())&&(status==="all"||c.status===status));
 function toggle(id:string){setSelected(old=>old.includes(id)?old.filter(x=>x!==id):[...old,id]);}
 function submit(e:FormEvent){e.preventDefault();if(!name.trim()||!email.includes("@")){setError("Revisa los datos");return;}setError("");setMessage("Alta simulada: no se ha enviado nada");}
 return <div className="lab" data-theme={dark?"dark":"light"}>
 <header className="flex items-center justify-between border-b border-border p-3"><strong>Atlas · entorno ficticio</strong><Button variant="outline" onClick={()=>setDark(!dark)}>Tema {dark?"claro":"oscuro"}</Button></header>
 <div className="shell"><aside className={"sidebar "+(closed?"closed":"")}><Button variant="outline" onClick={()=>setClosed(!closed)} aria-label="Cambiar ancho de navegación">☰</Button>
 <nav className="mt-4 flex flex-col gap-2" aria-label="Secciones">{["dashboard","clientes","alta"].map(p=><Button key={p} variant={page===p?"default":"outline"} onClick={()=>setPage(p)}>{closed?p[0].toUpperCase():p}</Button>)}</nav></aside>
 <main className="workspace"><h1 className="mb-4 text-2xl font-bold">{page==="dashboard"?"Resumen":page==="clientes"?"Clientes":"Alta de cliente"}</h1>
 <div className="mb-4 flex flex-wrap gap-2"><label>Rol simulado <Select value={role} onChange={e=>setRole(e.target.value)}><option value="viewer">Consulta</option><option value="operator">Operador</option></Select></label><label>Estado simulado <Select value={scenario} onChange={e=>setScenario(e.target.value)}>{["normal","loading","empty","error"].map(s=><option key={s}>{s}</option>)}</Select></label></div>
 {page==="dashboard"&&<><div className="metric-grid">{[["Clientes","4"],["Activos","2"],["Volumen",currency(2540)]].map(([label,value],i)=><Card key={label} style={{padding:historical?16:i===1?32:16}}><p className="fixture-muted">{label}</p><p className={i===1&&!historical?"text-lg":"text-3xl font-semibold"}>{value}</p></Card>)}</div><Card className="mt-4"><h2>Volumen por cliente</h2><div className="flex h-32 items-end gap-3" aria-label="Gráfico de volumen">{customers.map(c=><div key={c.id} title={c.name} style={{height:Math.max(3,c.volume/12),width:40,background:c.status==="active"?"#2455a4":"#e7a43a"}}/>)}</div></Card></>}
 {page==="clientes"&&<Card><div className="mb-3 flex flex-wrap items-center gap-2"><input className="border border-border p-2" placeholder="Buscar cliente" value={query} onChange={e=>setQuery(e.target.value)}/><Select aria-label="Estado" value={status} onChange={e=>setStatus(e.target.value)}><option value="all">Todos</option><option value="active">Activos</option><option value="pending">Pendientes</option></Select><span>{filtered.length} resultados</span><button className="legacy-action" onClick={()=>setPage("alta")}>Nuevo cliente</button></div>
 <fieldset className="mb-3 flex flex-wrap gap-2"><legend>Columnas visibles</legend>{columns.map(c=><label key={c}><input type="checkbox" checked={visible.includes(c)} onChange={()=>setVisible(old=>old.includes(c)?old.filter(x=>x!==c):columns.filter(x=>x===c||old.includes(x)))}/>{labels[c]}</label>)}<Button size="sm" variant="outline" onClick={()=>setVisible(old=>[...old].reverse())}>Invertir orden</Button></fieldset>
 <p>{selected.length} seleccionados</p><Button disabled={role!=="operator"||!selected.length} onClick={()=>setMessage("Acción masiva simulada: "+selected.length)}>Archivar selección</Button>
 {scenario==="loading"?<p>Cargando…</p>:scenario==="error"?<p>Error ficticio <Button onClick={()=>setScenario("normal")}>Reintentar</Button></p>:scenario==="empty"||!filtered.length?<p>Sin resultados</p>:<table className="customer-table"><thead><tr><th>Selección</th>{visible.map(c=><th key={c}>{labels[c]}</th>)}<th>Acciones</th></tr></thead><tbody>{filtered.map(c=><tr key={c.id}><td><input aria-label={"Seleccionar "+c.id} type="checkbox" checked={selected.includes(c.id)} onChange={()=>toggle(c.id)}/></td>{visible.map(k=><td key={k}>{k==="volume"?currency(c.volume):c[k]}</td>)}<td><button className="fixture-icon" onClick={()=>setMessage("Detalle ficticio "+c.id)}>⋯</button></td></tr>)}</tbody></table>}
 </Card>}
 {page==="alta"&&<Card><form className="flex max-w-md flex-col gap-3" noValidate onSubmit={submit}><label>Nombre<input className="block w-full border border-border p-2" value={name} onChange={e=>setName(e.target.value)}/></label><input className="border border-border p-2" placeholder="Correo electrónico" value={email} onChange={e=>setEmail(e.target.value)}/>{error&&<p className="text-red-500">{error}</p>}<Button type="submit">Guardar</Button><Button variant="outline" onClick={()=>setPage("clientes")}>Cancelar</Button></form></Card>}
 {message&&<p className="mt-4">{message}</p>}</main></div></div>;
}
