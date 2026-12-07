import { WorkspaceScopePicker } from "../components/WorkspaceScopePicker";

interface WorkspaceScopeProps {
  onGenerated: () => void;
}

export function WorkspaceScope({ onGenerated }: WorkspaceScopeProps) {
  return (
    <WorkspaceScopePicker
      mode="startup"
      title="Choose workspace folders"
      intro="Choose a parent folder and select Inspect folder. Tick the code folders to include, then select Generate map to save the choice and build your workspace map."
      generateLabel="Generate map"
      autoInspectSavedProfile
      restoreSavedSelection
      onGenerated={onGenerated}
    />
  );
}
