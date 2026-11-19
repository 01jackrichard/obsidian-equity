import { PublicNav, Footer } from '@/components/public-nav';
import MarketsView from '@/components/markets-view';

export default function Page() {
  return (
    <>
      <PublicNav />
      <main className="public-markets">
        <MarketsView publicView />
      </main>
      <Footer />
    </>
  );
}
