// The project's pages: the overview and one chapter for each build, under
// a header whose tabs are the chapters. The lab (/lab) sits outside this.
import Footer from "@/components/site/Footer";
import Header from "@/components/site/Header";
import "@/components/site/site.css";

export default function SiteLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="site">
      <a className="skip" href="#main">
        Skip to the content
      </a>
      <Header />
      <main id="main" tabIndex={-1}>
        {children}
      </main>
      <Footer />
    </div>
  );
}
