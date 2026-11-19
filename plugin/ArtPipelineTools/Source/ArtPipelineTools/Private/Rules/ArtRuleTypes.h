#pragma once

#include "CoreMinimal.h"
#include "Dom/JsonObject.h"
#include "UObject/SoftObjectPath.h"
#include "ArtRuleTypes.generated.h"

// Editable mirrors of the rule-library JSON (docs/UE_EDITOR_PANEL_SPEC.md 3.3-3.6).
// shared/ue_rules.py is the source of truth for the contract; ArtRuleJson.cpp mirrors it.
// Each struct keeps the JSON object it was read from in `Source` so unknown keys survive a save.

UENUM()
enum class EArtRulePolicy : uint8
{
    Observe,
    Enforce
};

UENUM()
enum class EArtRuleSeverity : uint8
{
    Error,
    Warning
};

UENUM()
enum class EArtCheckSeverity : uint8
{
    Inherit UMETA(DisplayName = "用规则级别"),
    Error,
    Warning,
    Info
};

UENUM()
enum class EArtFixPolicy : uint8
{
    AutoSafe UMETA(DisplayName = "auto_safe"),
    Assisted UMETA(DisplayName = "assisted"),
    Manual UMETA(DisplayName = "manual")
};

UENUM()
enum class EArtCompareOp : uint8
{
    Eq UMETA(DisplayName = "eq"),
    Ne UMETA(DisplayName = "ne"),
    Lt UMETA(DisplayName = "lt"),
    Le UMETA(DisplayName = "le"),
    Gt UMETA(DisplayName = "gt"),
    Ge UMETA(DisplayName = "ge"),
    Between UMETA(DisplayName = "between"),
    In UMETA(DisplayName = "in"),
    NotIn UMETA(DisplayName = "not_in"),
    Wildcard UMETA(DisplayName = "wildcard"),
    ContainsAll UMETA(DisplayName = "contains_all"),
    Exists UMETA(DisplayName = "exists")
};

USTRUCT()
struct FArtCheck
{
    GENERATED_BODY()

    UPROPERTY(EditAnywhere, Category = "检查项", meta = (DisplayName = "CheckId"))
    FString CheckId;

    UPROPERTY(EditAnywhere, Category = "检查项", meta = (DisplayName = "启用"))
    bool bEnabled = true;

    /** Capability id, e.g. Texture.SRGB or Prop.NaniteSettings.bEnabled. */
    UPROPERTY(EditAnywhere, Category = "检查项", meta = (DisplayName = "能力"))
    FString Capability;

    /** LOD0 / all_lods / max_side ... depending on the capability. Empty = none. */
    UPROPERTY(EditAnywhere, Category = "检查项", meta = (DisplayName = "目标"))
    FString Target;

    UPROPERTY(EditAnywhere, Category = "检查项", meta = (DisplayName = "比较"))
    EArtCompareOp Op = EArtCompareOp::Eq;

    /** Threshold as JSON text: false, 1024, "TF_Nearest", [2, 4], ["TC_Grayscale"]. Empty = no value (exists). */
    UPROPERTY(EditAnywhere, Category = "检查项", meta = (DisplayName = "阈值 (JSON)"))
    FString ValueJson;

    UPROPERTY(EditAnywhere, Category = "检查项", meta = (DisplayName = "问题级别"))
    EArtCheckSeverity Severity = EArtCheckSeverity::Inherit;

    UPROPERTY(EditAnywhere, Category = "检查项", meta = (DisplayName = "修复策略"))
    EArtFixPolicy FixPolicy = EArtFixPolicy::Manual;

    UPROPERTY(EditAnywhere, Category = "检查项", meta = (DisplayName = "说明"))
    FString Message;

    TSharedPtr<FJsonObject> Source;
};

USTRUCT()
struct FArtWaiver
{
    GENERATED_BODY()

    /** Package path of the asset, wildcards allowed. */
    UPROPERTY(EditAnywhere, Category = "豁免", meta = (DisplayName = "资源"))
    FString Asset;

    /** check_id, or * for the whole rule. */
    UPROPERTY(EditAnywhere, Category = "豁免", meta = (DisplayName = "CheckId"))
    FString CheckId = TEXT("*");

    UPROPERTY(EditAnywhere, Category = "豁免", meta = (DisplayName = "原因"))
    FString Reason;

    UPROPERTY(EditAnywhere, Category = "豁免", meta = (DisplayName = "批准人"))
    FString By;

    /** YYYY-MM-DD */
    UPROPERTY(EditAnywhere, Category = "豁免", meta = (DisplayName = "日期"))
    FString Date;

    /** YYYY-MM-DD, empty = never. */
    UPROPERTY(EditAnywhere, Category = "豁免", meta = (DisplayName = "过期"))
    FString Expires;

    TSharedPtr<FJsonObject> Source;
};

USTRUCT()
struct FArtChainStep
{
    GENERATED_BODY()

    /** Follows hard asset-registry dependencies to assets of this class. */
    UPROPERTY(EditAnywhere, Category = "链", meta = (DisplayName = "类", MetaClass = "/Script/CoreUObject.Object"))
    FSoftClassPath Class;
};

USTRUCT()
struct FArtRule
{
    GENERATED_BODY()

    UPROPERTY(EditAnywhere, Category = "规则", meta = (DisplayName = "RuleId"))
    FString RuleId;

    UPROPERTY(EditAnywhere, Category = "规则", meta = (DisplayName = "显示名"))
    FString DisplayName;

    /** Folder under the rules root; changing it moves the file on save. Not stored in the JSON. */
    UPROPERTY(EditAnywhere, Category = "规则", meta = (DisplayName = "文件夹"))
    FString Folder;

    UPROPERTY(EditAnywhere, Category = "规则", meta = (DisplayName = "规则组"))
    TArray<FString> Groups;

    UPROPERTY(EditAnywhere, Category = "规则", meta = (DisplayName = "排序"))
    int32 FolderOrder = 0;

    UPROPERTY(EditAnywhere, Category = "范围", meta = (DisplayName = "资源类", MetaClass = "/Script/CoreUObject.Object"))
    FSoftClassPath AssetClass;

    /** Package folders, e.g. /Game/Characters. Empty = /Game. */
    UPROPERTY(EditAnywhere, Category = "范围", meta = (DisplayName = "包含目录"))
    TArray<FString> IncludePaths;

    UPROPERTY(EditAnywhere, Category = "范围", meta = (DisplayName = "排除目录"))
    TArray<FString> ExcludePaths;

    /** * and ? only, case-insensitive. Empty = every name. */
    UPROPERTY(EditAnywhere, Category = "范围", meta = (DisplayName = "名称通配"))
    TArray<FString> NamePatterns;

    UPROPERTY(EditAnywhere, Category = "策略", meta = (DisplayName = "策略"))
    EArtRulePolicy Policy = EArtRulePolicy::Observe;

    UPROPERTY(EditAnywhere, Category = "策略", meta = (DisplayName = "标签"))
    TArray<FString> Tags;

    UPROPERTY(EditAnywhere, Category = "策略", meta = (DisplayName = "启用"))
    bool bEnabled = true;

    /** Off = trial run: issues are reported as info with trial=true. */
    UPROPERTY(EditAnywhere, Category = "策略", meta = (DisplayName = "正式 Active"))
    bool bActive = false;

    UPROPERTY(EditAnywhere, Category = "策略", meta = (DisplayName = "级别"))
    EArtRuleSeverity Severity = EArtRuleSeverity::Error;

    UPROPERTY(EditAnywhere, Category = "组合", meta = (DisplayName = "组合规则"))
    bool bComposite = false;

    UPROPERTY(EditAnywhere, Category = "组合", meta = (DisplayName = "子规则", EditCondition = "bComposite"))
    TArray<FString> Children;

    UPROPERTY(EditAnywhere, Category = "组合", meta = (DisplayName = "依赖链", EditCondition = "bComposite"))
    TArray<FArtChainStep> Chain;

    UPROPERTY(EditAnywhere, Category = "检查项", meta = (DisplayName = "检查项", TitleProperty = "CheckId"))
    TArray<FArtCheck> Checks;

    UPROPERTY(EditAnywhere, Category = "豁免", meta = (DisplayName = "豁免", TitleProperty = "Asset"))
    TArray<FArtWaiver> Waivers;

    TSharedPtr<FJsonObject> Source;
};

USTRUCT()
struct FArtRuleSet
{
    GENERATED_BODY()

    UPROPERTY(VisibleAnywhere, Category = "规则集", meta = (DisplayName = "SetId"))
    FString SetId;

    UPROPERTY(VisibleAnywhere, Category = "规则集", meta = (DisplayName = "显示名"))
    FString DisplayName;

    UPROPERTY(VisibleAnywhere, Category = "规则集", meta = (DisplayName = "包含规则组"))
    TArray<FString> IncludeGroups;

    UPROPERTY(VisibleAnywhere, Category = "规则集", meta = (DisplayName = "包含规则"))
    TArray<FString> IncludeRules;

    UPROPERTY(VisibleAnywhere, Category = "规则集", meta = (DisplayName = "排除规则"))
    TArray<FString> ExcludeRules;
};
