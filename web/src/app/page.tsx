import { redirect } from "next/navigation";

/** For owners. A tablet starts at /record, where the pairing page sends it. */
export default function Home() {
  redirect("/dashboard");
}
