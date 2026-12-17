import {
  Activity,
  AlertTriangle,
  BookOpen,
  Calendar,
  ClipboardList,
  FlaskConical,
  GitBranch,
  Inbox,
  LayoutDashboard,
  MessageSquare,
  Settings,
  Users,
  Workflow,
} from "lucide-react";

export const NAV_ITEMS = [
  { href: "/overview", label: "Overview", icon: LayoutDashboard },
  { href: "/leads", label: "All Leads", icon: Users },
  { href: "/pipeline", label: "Pipeline", icon: GitBranch },
  { href: "/conversations", label: "Conversations", icon: MessageSquare },
  { href: "/bookings", label: "Bookings", icon: Calendar },
  { href: "/simulator", label: "Lead Simulator", icon: FlaskConical },
  { href: "/workflows", label: "Workflows", icon: Workflow },
  { href: "/reviews", label: "Human Review", icon: Inbox },
  { href: "/errors", label: "Error Queue", icon: AlertTriangle },
  { href: "/evaluation", label: "Evaluation", icon: ClipboardList },
  { href: "/audit", label: "Audit Logs", icon: Activity },
  { href: "/settings", label: "Settings", icon: Settings },
] as const;

export const PAGE_TITLES: Record<string, string> = {
  "/overview": "Overview",
  "/leads": "All Leads",
  "/pipeline": "Pipeline",
  "/conversations": "Conversations",
  "/bookings": "Bookings",
  "/simulator": "Lead Simulator",
  "/workflows": "Workflows",
  "/reviews": "Human Review",
  "/errors": "Error Queue",
  "/evaluation": "Evaluation",
  "/audit": "Audit Logs",
  "/settings": "Settings",
};

export { BookOpen };
