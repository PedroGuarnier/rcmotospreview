import { AreaLogada } from "@/components/Sessao";
import { METADADOS_DO_APP } from "@/lib/appInstalavel";

export const metadata = METADADOS_DO_APP;

export default function LayoutSistema({ children }: { children: React.ReactNode }) {
  return <AreaLogada>{children}</AreaLogada>;
}
