export type Customer = { id:string; name:string; email:string; status:"active"|"pending"; volume:number };
export const customers: Customer[] = [
{id:"LAB-001",name:"Acme Ficticia",email:"acme@example.invalid",status:"active",volume:1200},
{id:"LAB-002",name:"Nube de Pruebas",email:"nube@example.invalid",status:"pending",volume:450},
{id:"LAB-003",name:"Organización de nombre extraordinariamente largo para verificar truncado",email:"long-name@example.invalid",status:"active",volume:890},
{id:"LAB-004",name:"Taller Sintético",email:"taller@example.invalid",status:"pending",volume:0}
];
export const currency = (n:number) => new Intl.NumberFormat("es-ES",{style:"currency",currency:"EUR"}).format(n);
