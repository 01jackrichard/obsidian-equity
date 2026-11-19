import {notFound} from 'next/navigation';
import {PublicNav,Footer} from '@/components/public-nav';
import {pages} from '@/lib/content';
export function generateStaticParams(){return Object.keys(pages).map(slug=>({slug}));}
export default async function Content({params}:{params:Promise<{slug:string}>}){const {slug}=await params;const page=pages[slug];if(!page)notFound();return <><PublicNav/><main className="editorial"><div className="eyebrow">OBSIDIAN EQUITY / {slug.replaceAll('-',' ').toUpperCase()}</div><h1>{page.title}</h1><p className="intro">{page.intro}</p>{page.sections.map(([title,copy],i)=><section key={title}><span>0{i+1}</span><div><h2>{title}</h2><p>{copy}</p></div></section>)}</main><Footer/></>}
