#pragma once

#include "CoreMinimal.h"
#include "Dom/JsonObject.h"
#include "Rules/ArtRuleTypes.h"

/**
 * C++ mirror of shared/ue_rules.py: contract validation, compare semantics, scope matching and the
 * snake_case JSON mapping. Messages match the Python ones so the shared fixtures
 * (tests/fixtures/ue_rules/) can be asserted on both sides.
 */
namespace ArtRuleJson
{
    extern const TCHAR* RuleSchema;
    extern const TCHAR* RuleSetSchema;
    extern const TCHAR* ImportCheckSchema;
    extern const TCHAR* SetsDir;

    TArray<FString> ValidateRule(const TSharedPtr<FJsonObject>& Payload);
    TArray<FString> ValidateRuleSet(const TSharedPtr<FJsonObject>& Payload);
    TArray<FString> ValidateImportCheck(const TSharedPtr<FJsonObject>& Payload, const TSet<FString>* KnownRuleIds = nullptr);

    /** Returns false (with OutError) when the values cannot be compared, mirroring CompareError. */
    bool Compare(const FString& Op, const TSharedPtr<FJsonValue>& Actual, const TSharedPtr<FJsonValue>& Expected,
                 bool& bOutResult, FString& OutError);
    bool WildcardMatch(const FString& Name, const FString& Pattern);
    bool InScope(const TArray<FString>& IncludePaths, const TArray<FString>& ExcludePaths,
                 const TArray<FString>& NamePatterns, const FString& ObjectPath);

    /** Payload must already pass ValidateRule. */
    FArtRule RuleFromJson(const TSharedPtr<FJsonObject>& Payload);
    /** Threshold texts that are not valid JSON are reported in OutErrors (and left out of the payload). */
    TSharedRef<FJsonObject> RuleToJson(const FArtRule& Rule, TArray<FString>* OutErrors = nullptr);
    /** Payload must already pass ValidateRuleSet. */
    FArtRuleSet RuleSetFromJson(const TSharedPtr<FJsonObject>& Payload);

    FString OpToken(EArtCompareOp Op);

    TSharedPtr<FJsonObject> ParseObject(const FString& Text, FString& OutError);
    /** Parses any JSON value (used for check thresholds). Empty text = nullptr without error. */
    TSharedPtr<FJsonValue> ParseValue(const FString& Text, FString& OutError);
    FString Serialize(const TSharedRef<FJsonObject>& Object);
    FString SerializeValue(const TSharedPtr<FJsonValue>& Value);
}
