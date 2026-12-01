import type { Metadata } from 'next';
import './style.css';
export const metadata: Metadata = {title:'Carteira BR',description:'Sua carteira de ações brasileiras, com dados rastreáveis.'};
export default function Layout({children}:{children:React.ReactNode}) {return <html lang="pt-BR"><body>{children}</body></html>}
