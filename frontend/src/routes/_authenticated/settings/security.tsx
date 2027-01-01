import { useState } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertDialog } from "@astryxdesign/core/AlertDialog";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Dialog, DialogHeader } from "@astryxdesign/core/Dialog";
import { Divider } from "@astryxdesign/core/Divider";
import { Grid } from "@astryxdesign/core/Grid";
import { Heading } from "@astryxdesign/core/Heading";
import { useClipboard } from "@astryxdesign/core/hooks";
import { Link } from "@astryxdesign/core/Link";
import { Skeleton } from "@astryxdesign/core/Skeleton";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { StatusDot } from "@astryxdesign/core/StatusDot";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useOrganization } from "@/contexts/OrganizationContext";
import { useAuth } from "@/hooks/useAuth";
import { apiErrorMessage, endpoints } from "@/lib/api";
import { parseTimestamp } from "@/lib/chain";
import type { TwoFactorSetup } from "@/lib/types";

export const Route = createFileRoute("/_authenticated/settings/security")({
  validateSearch: (search: Record<string, unknown>): { required?: boolean } =>
    search["required"] === 1 || search["required"] === "1" || search["required"] === true ? { required: true } : {},
  head: () => ({ meta: [{ title: "Security — MKChain" }, { name: "robots", content: "noindex" }] }),
  component: SecurityPage,
});

const STATUS_KEY = ["2fa-status"] as const;

/** Six digits from an authenticator or the recovery email; spaces and dashes are dropped. */
function digitsOnly(value: string) {
  return value.replace(/\D/g, "").slice(0, 6);
}

/** An authenticator code (6 digits) or a backup code (8 lowercase letters and digits). */
function normalizeSecondFactor(value: string) {
  return value.replace(/[\s-]/g, "").toLowerCase().slice(0, 8);
}

/** TextInput's error state for a failed request, or nothing. */
function errorStatus(request: { isError: boolean; error: unknown }) {
  return request.isError ? { status: { type: "error" as const, message: apiErrorMessage(request.error) } } : {};
}

function isSecondFactor(value: string) {
  return /^\d{6}$/.test(value) || /^[a-z0-9]{8}$/.test(value);
}

function sinceDate(value: string) {
  const d = parseTimestamp(value);
  return d ? d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }) : null;
}

export function SecurityPage() {
  const { required } = Route.useSearch();
  const status = useQuery({ queryKey: STATUS_KEY, queryFn: endpoints.twoFactorStatus });
  // The organization's rule is satisfied once 2FA is on
  const showRequired = required && status.data?.is_enabled !== true;

  return (
    <VStack gap={8} className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-6">
      <VStack gap={1}>
        <Heading level={1} type="display-3" weight="medium">
          Security
        </Heading>
        <Text color="secondary">Protect your sign-in to MKChain</Text>
      </VStack>

      {showRequired ? (
        <Banner
          status="warning"
          title="Your organization requires two-factor authentication"
          description="Set it up below to keep using MKChain. Other pages stay locked until you do."
        />
      ) : null}

      <TwoFactorCard />
    </VStack>
  );
}

function TwoFactorCard() {
  const { organizations, loading: orgsLoading } = useOrganization();
  const { required } = Route.useSearch();
  const status = useQuery({ queryKey: STATUS_KEY, queryFn: endpoints.twoFactorStatus });
  const [isSettingUp, setIsSettingUp] = useState(false);

  // Setup is stored against an organization. A user blocked by their organization's
  // 2FA rule can't list organizations, so only rule it out when the list loaded empty.
  const hasNoOrganization =
    !required &&
    !orgsLoading &&
    organizations.length === 0 &&
    typeof window !== "undefined" &&
    !localStorage.getItem("currentOrgId");

  const isEnabled = status.data?.is_enabled === true;

  return (
    <Card padding={6}>
      <VStack gap={5}>
        <HStack gap={4} justify="between" vAlign="start" wrap="wrap">
          <VStack gap={1}>
            <Text weight="medium">Two-factor authentication</Text>
            <Text type="supporting" color="secondary">
              Ask for a code from an authenticator app as well as your password
            </Text>
          </VStack>
          {status.isLoading ? (
            <Skeleton width={96} height={20} />
          ) : status.data ? (
            <HStack gap={1.5} vAlign="center">
              <StatusDot variant={isEnabled ? "success" : "neutral"} label={isEnabled ? "On" : "Off"} />
              <Text type="supporting" color="secondary">
                {isEnabled
                  ? status.data.verified_at && sinceDate(status.data.verified_at)
                    ? `On since ${sinceDate(status.data.verified_at)}`
                    : "On"
                  : "Off"}
              </Text>
            </HStack>
          ) : null}
        </HStack>

        <Divider />

        {status.isLoading ? (
          <Skeleton width="100%" height={40} />
        ) : status.isError ? (
          <Banner status="error" title="Couldn't load your 2FA status" description={apiErrorMessage(status.error)} />
        ) : isEnabled ? (
          <EnabledActions />
        ) : isSettingUp ? (
          <SetupFlow onClose={() => setIsSettingUp(false)} />
        ) : hasNoOrganization ? (
          <VStack gap={3}>
            <Text color="secondary">Create or join an organization before turning on two-factor authentication.</Text>
            <HStack>
              <Button label="Create an organization" variant="secondary" href="/onboarding/organization" />
            </HStack>
          </VStack>
        ) : (
          <VStack gap={3}>
            <Text color="secondary">
              You'll need an authenticator app such as 1Password, Google Authenticator or Authy on your phone.
            </Text>
            <HStack>
              <Button label="Set up two-factor authentication" variant="primary" onClick={() => setIsSettingUp(true)} />
            </HStack>
          </VStack>
        )}
      </VStack>
    </Card>
  );
}

/** Scan, confirm with a code, then save the backup codes. */
function SetupFlow({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient();
  const [code, setCode] = useState("");
  const [enabledCodes, setEnabledCodes] = useState<string[] | null>(null);

  // A new secret each time setup starts; 2FA stays off until the code is confirmed.
  const setup = useQuery<TwoFactorSetup>({
    queryKey: ["2fa-setup"],
    queryFn: endpoints.twoFactorSetup,
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
  });

  const enable = useMutation({
    mutationFn: () => endpoints.twoFactorEnable(code),
    onSuccess: () => setEnabledCodes(setup.data?.backup_codes ?? []),
  });

  function finish() {
    queryClient.invalidateQueries({ queryKey: STATUS_KEY });
    onClose();
  }

  if (enabledCodes) {
    return (
      <VStack gap={5}>
        <Banner status="success" title="Two-factor authentication is on" />
        <BackupCodes
          codes={enabledCodes}
          intro="Each code signs you in once if your phone isn't with you. They won't be shown again."
        />
        <HStack>
          <Button label="I've saved my backup codes" variant="primary" onClick={finish} />
        </HStack>
      </VStack>
    );
  }

  if (setup.isLoading) {
    return (
      <HStack gap={6} vAlign="start" wrap="wrap">
        <Skeleton width={192} height={192} />
        <VStack gap={3}>
          <Skeleton width={260} height={20} index={1} />
          <Skeleton width={260} height={40} index={2} />
        </VStack>
      </HStack>
    );
  }

  if (setup.isError || !setup.data) {
    return (
      <VStack gap={3}>
        <Banner status="error" title="Couldn't start setup" description={apiErrorMessage(setup.error)} />
        <HStack gap={2}>
          <Button label="Try again" variant="secondary" onClick={() => setup.refetch()} />
          <Button label="Cancel" variant="ghost" onClick={onClose} />
        </HStack>
      </VStack>
    );
  }

  const canSubmit = /^\d{6}$/.test(code);

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (canSubmit) enable.mutate();
      }}
    >
      <HStack gap={6} vAlign="start" wrap="wrap">
        <img
          src={setup.data.qr_code_url}
          alt="QR code to add MKChain to your authenticator app"
          width={192}
          height={192}
          className="h-48 w-48 shrink-0 rounded-md"
        />
        <VStack gap={4} className="min-w-64 flex-1">
          <VStack gap={1}>
            <Text weight="medium">1. Scan the code with your authenticator app</Text>
            <Text type="supporting" color="secondary">
              Can't scan it? Enter this key instead
            </Text>
            <Text type="code" className="break-all">
              {setup.data.secret.replace(/(.{4})/g, "$1 ").trim()}
            </Text>
          </VStack>
          <VStack gap={2}>
            <Text weight="medium">2. Enter the 6-digit code it shows</Text>
            <TextInput
              label="Code from your app"
              isLabelHidden
              value={code}
              onChange={(v) => setCode(digitsOnly(v))}
              inputMode="numeric"
              autoComplete="one-time-code"
              placeholder="123456"
              width={160}
              hasAutoFocus
              {...errorStatus(enable)}
            />
          </VStack>
          <HStack gap={2}>
            <Button
              label="Turn on"
              variant="primary"
              type="submit"
              isDisabled={!canSubmit}
              isLoading={enable.isPending}
            />
            <Button label="Cancel" variant="ghost" onClick={onClose} />
          </HStack>
        </VStack>
      </HStack>
    </form>
  );
}

/** What a user with 2FA on can do: new backup codes, or turn it off. */
function EnabledActions() {
  const [dialog, setDialog] = useState<"none" | "disable" | "recover">("none");
  const [confirmRegenerate, setConfirmRegenerate] = useState(false);
  const [newCodes, setNewCodes] = useState<string[] | null>(null);

  const regenerate = useMutation({
    mutationFn: endpoints.regenerateBackupCodes,
    onSuccess: (codes) => {
      setConfirmRegenerate(false);
      setNewCodes(codes);
    },
  });

  return (
    <VStack gap={4}>
      <VStack gap={3}>
        <VStack gap={1}>
          <Text weight="medium">Backup codes</Text>
          <Text type="supporting" color="secondary">
            Making new codes cancels the old ones. Do it if you've used most of them or think someone saw them.
          </Text>
        </VStack>
        {regenerate.isError ? (
          <Banner status="error" title="Couldn't make new codes" description={apiErrorMessage(regenerate.error)} />
        ) : null}
        <HStack>
          <Button label="Make new backup codes" variant="secondary" onClick={() => setConfirmRegenerate(true)} />
        </HStack>
      </VStack>

      <Divider />

      <VStack gap={3}>
        <VStack gap={1}>
          <Text weight="medium">Turn off two-factor authentication</Text>
          <Text type="supporting" color="secondary">
            Needs a code from your authenticator app or a backup code
          </Text>
        </VStack>
        <HStack>
          <Button label="Turn off" variant="destructive" onClick={() => setDialog("disable")} />
        </HStack>
      </VStack>

      <AlertDialog
        isOpen={confirmRegenerate}
        onOpenChange={setConfirmRegenerate}
        title="Make new backup codes?"
        description="Your current backup codes stop working straight away."
        actionLabel="Make new codes"
        actionVariant="primary"
        isActionLoading={regenerate.isPending}
        onAction={() => regenerate.mutate()}
      />

      <Dialog isOpen={newCodes !== null} onOpenChange={(open) => !open && setNewCodes(null)} purpose="required" width={480}>
        <VStack gap={5}>
          <DialogHeader title="Your new backup codes" />
          <BackupCodes codes={newCodes ?? []} intro="Your old codes no longer work. These won't be shown again." />
          <HStack justify="end">
            <Button label="I've saved them" variant="primary" onClick={() => setNewCodes(null)} />
          </HStack>
        </VStack>
      </Dialog>

      <DisableDialog
        isOpen={dialog === "disable"}
        onClose={() => setDialog("none")}
        onLostEverything={() => setDialog("recover")}
      />
      <RecoveryDialog isOpen={dialog === "recover"} onClose={() => setDialog("none")} />
    </VStack>
  );
}

function DisableDialog({
  isOpen,
  onClose,
  onLostEverything,
}: {
  isOpen: boolean;
  onClose: () => void;
  onLostEverything: () => void;
}) {
  const queryClient = useQueryClient();
  const [code, setCode] = useState("");

  const disable = useMutation({
    mutationFn: () => endpoints.twoFactorDisable(code),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: STATUS_KEY });
      close();
    },
  });

  function close() {
    setCode("");
    disable.reset();
    onClose();
  }

  const canSubmit = isSecondFactor(code);

  return (
    <Dialog isOpen={isOpen} onOpenChange={(open) => !open && close()} purpose="form" width={440}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (canSubmit) disable.mutate();
        }}
      >
        <VStack gap={5}>
          <DialogHeader
            title="Turn off two-factor authentication"
            subtitle="Signing in will only need your password"
            onOpenChange={(open) => !open && close()}
          />
          <TextInput
            label="Authenticator or backup code"
            description="6 digits from your app, or one of your 8-character backup codes"
            value={code}
            onChange={(v) => setCode(normalizeSecondFactor(v))}
            autoComplete="one-time-code"
            autoCapitalize="off"
            hasSpellCheck={false}
            hasAutoFocus
            {...errorStatus(disable)}
          />
          <Link
            href="#"
            onClick={(e: React.MouseEvent) => {
              e.preventDefault();
              close();
              onLostEverything();
            }}
          >
            Lost your phone and your backup codes?
          </Link>
          <HStack gap={2} justify="end">
            <Button label="Cancel" variant="ghost" onClick={close} />
            <Button
              label="Turn off"
              variant="destructive"
              type="submit"
              isDisabled={!canSubmit}
              isLoading={disable.isPending}
            />
          </HStack>
        </VStack>
      </form>
    </Dialog>
  );
}

/** Lost both factors: prove the inbox instead. The session already proved the password. */
function RecoveryDialog({ isOpen, onClose }: { isOpen: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const [code, setCode] = useState("");
  const [isDone, setIsDone] = useState(false);

  const sendCode = useMutation({ mutationFn: endpoints.twoFactorRecoveryRequest });
  const verify = useMutation({
    mutationFn: () => endpoints.twoFactorRecoveryVerify(code),
    onSuccess: () => setIsDone(true),
  });

  function close() {
    if (isDone) queryClient.invalidateQueries({ queryKey: STATUS_KEY });
    setCode("");
    setIsDone(false);
    sendCode.reset();
    verify.reset();
    onClose();
  }

  const email = user?.email;
  const canSubmit = /^\d{6}$/.test(code);

  return (
    <Dialog isOpen={isOpen} onOpenChange={(open) => !open && close()} purpose="form" width={460}>
      <VStack gap={5}>
        <DialogHeader title="Recover with your email" onOpenChange={(open) => !open && close()} />

        {isDone ? (
          <>
            <Banner
              status="success"
              title="Two-factor authentication is off"
              description="We've emailed you a notice. Set it up again with your new phone when you can."
            />
            <HStack justify="end">
              <Button label="Done" variant="primary" onClick={close} />
            </HStack>
          </>
        ) : !sendCode.isSuccess ? (
          <>
            <Text color="secondary">
              We'll email a one-time code to {email ? <Text weight="medium">{email}</Text> : "the address on your account"}.
              Entering it turns off two-factor authentication so you can set it up again.
            </Text>
            {sendCode.isError ? (
              <Banner status="error" title="Couldn't send the email" description={apiErrorMessage(sendCode.error)} />
            ) : null}
            <HStack gap={2} justify="end">
              <Button label="Cancel" variant="ghost" onClick={close} />
              <Button
                label="Email me a code"
                variant="primary"
                isLoading={sendCode.isPending}
                onClick={() => sendCode.mutate()}
              />
            </HStack>
          </>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (canSubmit) verify.mutate();
            }}
          >
            <VStack gap={5}>
              <Text color="secondary">
                Check your inbox for a 6-digit code. It works for {sendCode.data.expires_in_minutes} minutes.
              </Text>
              <TextInput
                label="Code from the email"
                value={code}
                onChange={(v) => setCode(digitsOnly(v))}
                inputMode="numeric"
                autoComplete="one-time-code"
                placeholder="123456"
                width={160}
                hasAutoFocus
                {...errorStatus(verify)}
              />
              <HStack gap={2} justify="between" wrap="wrap">
                <Button
                  label="Send a new code"
                  variant="ghost"
                  isLoading={sendCode.isPending}
                  onClick={() => {
                    setCode("");
                    verify.reset();
                    sendCode.mutate();
                  }}
                />
                <HStack gap={2}>
                  <Button label="Cancel" variant="ghost" onClick={close} />
                  <Button
                    label="Turn off 2FA"
                    variant="destructive"
                    type="submit"
                    isDisabled={!canSubmit}
                    isLoading={verify.isPending}
                  />
                </HStack>
              </HStack>
            </VStack>
          </form>
        )}
      </VStack>
    </Dialog>
  );
}

function BackupCodes({ codes, intro }: { codes: string[]; intro: string }) {
  const { copy, isCopied } = useClipboard({ announce: "Backup codes copied" });
  const text = codes.join("\n");

  function download() {
    const blob = new Blob([`MKChain backup codes\nEach code works once.\n\n${text}\n`], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "mkchain-backup-codes.txt";
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <VStack gap={3}>
      <Text type="supporting" color="secondary">
        {intro}
      </Text>
      <Card padding={4}>
        <Grid columns={2} gap={2}>
          {codes.map((c) => (
            <Text key={c} type="code" hasTabularNumbers>
              {c}
            </Text>
          ))}
        </Grid>
      </Card>
      <HStack gap={2}>
        <Button label={isCopied ? "Copied" : "Copy"} variant="secondary" onClick={() => copy(text)} />
        <Button label="Download" variant="secondary" onClick={download} />
      </HStack>
    </VStack>
  );
}
