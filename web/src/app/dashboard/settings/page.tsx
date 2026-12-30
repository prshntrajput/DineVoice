"use client";

import { useMe } from "@/features/auth/useMe";
import { Managers } from "@/features/settings/Managers";
import { MenuWords } from "@/features/settings/MenuWords";
import { OwnPassword } from "@/features/settings/OwnPassword";
import { Tablets } from "@/features/settings/Tablets";
import { AiCostSection } from "@/features/usage/AiCostSection";

export default function SettingsPage() {
  const me = useMe().data;
  if (!me) return null;
  // Hiding is only for comfort. Our API refuses a manager who asks for the owner's things.
  const isOwner = me.role === "owner";
  return (
    <>
      <h1 className="mb-6 text-4xl font-bold">Settings</h1>
      {isOwner && <Tablets />}
      {isOwner && <Managers />}
      <MenuWords />
      {isOwner && <AiCostSection />}
      <OwnPassword email={me.email} />
    </>
  );
}
