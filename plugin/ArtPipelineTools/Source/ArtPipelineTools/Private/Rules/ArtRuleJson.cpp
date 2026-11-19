#include "Rules/ArtRuleJson.h"

#include "Internationalization/Regex.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"

namespace ArtRuleJson
{
const TCHAR* RuleSchema = TEXT("art_pipeline.ue_rule.v1");
const TCHAR* RuleSetSchema = TEXT("art_pipeline.ue_rule_set.v1");
const TCHAR* ImportCheckSchema = TEXT("art_pipeline.import_check.v1");
const TCHAR* SetsDir = TEXT("_sets");
}

namespace
{
using FJsonValuePtr = TSharedPtr<FJsonValue>;

const TCHAR* const CompareOps[] = {
    TEXT("eq"), TEXT("ne"), TEXT("lt"), TEXT("le"), TEXT("gt"), TEXT("ge"), TEXT("between"),
    TEXT("in"), TEXT("not_in"), TEXT("wildcard"), TEXT("contains_all"), TEXT("exists")};
const TCHAR* const FixLevels[] = {TEXT("auto_safe"), TEXT("assisted"), TEXT("manual")};
const TCHAR* const CheckSeverities[] = {TEXT("error"), TEXT("warning"), TEXT("info")};

const TCHAR* IdPattern = TEXT("^[A-Za-z0-9_.-]+$");
const TCHAR* CapabilityPattern = TEXT("^[A-Za-z][A-Za-z0-9]*(\\.[A-Za-z0-9_\\[\\]]+)+$");
const TCHAR* PackagePathPattern = TEXT("^/[A-Za-z0-9_]+(/[A-Za-z0-9_ .-]+)*$");
const TCHAR* ClassPathPattern = TEXT("^/[A-Za-z0-9_]+(/[A-Za-z0-9_ .-]+)*\\.[A-Za-z0-9_]+$");
const TCHAR* DatePattern = TEXT("^\\d{4}-\\d{2}-\\d{2}$");

template <size_t N>
bool OneOf(const FString& Value, const TCHAR* const (&Options)[N])
{
    for (const TCHAR* Option : Options)
    {
        if (Value.Equals(Option, ESearchCase::CaseSensitive))
        {
            return true;
        }
    }
    return false;
}

/** Python re.fullmatch: ICU's $ also matches before a trailing newline, so line breaks are rejected up front. */
bool FullMatch(const FString& Value, const TCHAR* Pattern)
{
    if (Value.Contains(TEXT("\n")) || Value.Contains(TEXT("\r")))
    {
        return false;
    }
    const FRegexPattern Regex(Pattern);
    FRegexMatcher Matcher(Regex, Value);
    return Matcher.FindNext();
}

bool IsNull(const FJsonValuePtr& Value)
{
    return !Value.IsValid() || Value->Type == EJson::Null || Value->Type == EJson::None;
}

bool IsNumber(const FJsonValuePtr& Value)
{
    return Value.IsValid() && Value->Type == EJson::Number;
}

bool IsString(const FJsonValuePtr& Value)
{
    return Value.IsValid() && Value->Type == EJson::String;
}

bool IsNonEmptyString(const FJsonValuePtr& Value)
{
    return IsString(Value) && !Value->AsString().IsEmpty();
}

bool IsArray(const FJsonValuePtr& Value)
{
    return Value.IsValid() && Value->Type == EJson::Array;
}

bool IsObject(const FJsonValuePtr& Value)
{
    return Value.IsValid() && Value->Type == EJson::Object;
}

bool IsIntegral(const FJsonValuePtr& Value)
{
    return IsNumber(Value) && FMath::Floor(Value->AsNumber()) == Value->AsNumber();
}

FJsonValuePtr Field(const TSharedPtr<FJsonObject>& Object, const FString& Key)
{
    return Object->TryGetField(Key);
}

/** Python json.dumps text for a number: ints without a fraction, other doubles in their shortest round-trip form. */
FString PyNumber(double Number)
{
    if (FMath::IsFinite(Number) && FMath::Abs(Number) < 9007199254740992.0 && Number == FMath::TruncToDouble(Number))
    {
        return FString::Printf(TEXT("%lld"), static_cast<int64>(Number));
    }
    FString Text;
    for (int32 Digits = 15; Digits <= 17; ++Digits)
    {
        Text = FString::Printf(TEXT("%.*g"), Digits, Number);
        if (FCString::Atod(*Text) == Number)
        {
            break;
        }
    }
    return Text;
}

/**
 * Writes Value the way Python's json.dumps(ensure_ascii=False) does, so files saved here and by
 * tools/generate_ue_rules.py are byte-identical. Indent < 0 is the single-line default form.
 */
void WritePython(FString& Out, const FJsonValuePtr& Value, int32 Indent, int32 Depth)
{
    const auto NewLine = [&Out, Indent](int32 Level)
    {
        if (Indent >= 0)
        {
            Out += TEXT("\n");
            Out += FString::ChrN(Indent * Level, TEXT(' '));
        }
    };
    const TCHAR* Separator = Indent >= 0 ? TEXT(",") : TEXT(", ");

    switch (Value.IsValid() ? Value->Type : EJson::Null)
    {
    case EJson::Boolean:
        Out += Value->AsBool() ? TEXT("true") : TEXT("false");
        break;
    case EJson::Number:
        Out += PyNumber(Value->AsNumber());
        break;
    case EJson::String:
        Out += EscapeJsonString(Value->AsString());
        break;
    case EJson::Array:
    {
        const TArray<FJsonValuePtr>& Items = Value->AsArray();
        if (Items.IsEmpty())
        {
            Out += TEXT("[]");
            break;
        }
        Out += TEXT("[");
        for (int32 Index = 0; Index < Items.Num(); ++Index)
        {
            Out += Index > 0 ? Separator : TEXT("");
            NewLine(Depth + 1);
            WritePython(Out, Items[Index], Indent, Depth + 1);
        }
        NewLine(Depth);
        Out += TEXT("]");
        break;
    }
    case EJson::Object:
    {
        const TSharedPtr<FJsonObject> Object = Value->AsObject();
        if (!Object.IsValid() || Object->Values.IsEmpty())
        {
            Out += TEXT("{}");
            break;
        }
        Out += TEXT("{");
        bool bFirst = true;
        for (const auto& Pair : Object->Values)
        {
            Out += bFirst ? TEXT("") : Separator;
            bFirst = false;
            NewLine(Depth + 1);
            Out += EscapeJsonString(FString(*Pair.Key));
            Out += TEXT(": ");
            WritePython(Out, Pair.Value, Indent, Depth + 1);
        }
        NewLine(Depth);
        Out += TEXT("}");
        break;
    }
    default:
        Out += TEXT("null");
        break;
    }
}

/** Python str() of a JSON value, used where the Python messages interpolate a value. */
FString PyRepr(const FJsonValuePtr& Value)
{
    if (IsNull(Value))
    {
        return TEXT("None");
    }
    if (IsString(Value))
    {
        return Value->AsString();
    }
    if (Value->Type == EJson::Boolean)
    {
        return Value->AsBool() ? TEXT("True") : TEXT("False");
    }
    return ArtRuleJson::SerializeValue(Value);
}

bool Same(const FJsonValuePtr& A, const FJsonValuePtr& B)
{
    // bool must never equal 1/0: a SRGB=true check must not pass on an int property.
    const bool bABool = A.IsValid() && A->Type == EJson::Boolean;
    const bool bBBool = B.IsValid() && B->Type == EJson::Boolean;
    if (bABool || bBBool)
    {
        return bABool && bBBool && A->AsBool() == B->AsBool();
    }
    if (IsNumber(A) && IsNumber(B))
    {
        return A->AsNumber() == B->AsNumber();
    }
    if (IsString(A) && IsString(B))
    {
        return A->AsString().Equals(B->AsString(), ESearchCase::CaseSensitive);
    }
    if (IsArray(A) && IsArray(B))
    {
        const TArray<FJsonValuePtr>& Left = A->AsArray();
        const TArray<FJsonValuePtr>& Right = B->AsArray();
        if (Left.Num() != Right.Num())
        {
            return false;
        }
        for (int32 Index = 0; Index < Left.Num(); ++Index)
        {
            if (!Same(Left[Index], Right[Index]))
            {
                return false;
            }
        }
        return true;
    }
    if (IsNull(A) && IsNull(B))
    {
        return true;
    }
    return IsObject(A) && IsObject(B) && FJsonValue::CompareEqual(*A, *B);
}

bool Truthy(const FJsonValuePtr& Value)
{
    if (IsNull(Value))
    {
        return false;
    }
    switch (Value->Type)
    {
    case EJson::Boolean: return Value->AsBool();
    case EJson::Number: return Value->AsNumber() != 0.0;
    case EJson::String: return !Value->AsString().IsEmpty();
    case EJson::Array: return Value->AsArray().Num() > 0;
    case EJson::Object: return Value->AsObject().IsValid();
    default: return false;
    }
}

void CheckType(TArray<FString>& Errors, const TSharedPtr<FJsonObject>& Payload, const FString& Key, EJson Kind,
               const FString& Label, bool bRequired = true)
{
    if (!Payload->HasField(Key))
    {
        if (bRequired)
        {
            Errors.Add(FString::Printf(TEXT("%smissing %s"), *Label, *Key));
        }
        return;
    }
    const FJsonValuePtr Value = Field(Payload, Key);
    const bool bOk = Kind == EJson::Number ? IsIntegral(Value) : (Value.IsValid() && Value->Type == Kind);
    if (!bOk)
    {
        Errors.Add(FString::Printf(TEXT("%s%s has the wrong type"), *Label, *Key));
    }
}

void CheckStrList(TArray<FString>& Errors, const TSharedPtr<FJsonObject>& Payload, const FString& Key,
                  const FString& Label, const TCHAR* Pattern = nullptr)
{
    if (!Payload->HasField(Key))
    {
        return;
    }
    const FJsonValuePtr Value = Field(Payload, Key);
    bool bOk = IsArray(Value);
    if (bOk)
    {
        for (const FJsonValuePtr& Item : Value->AsArray())
        {
            bOk &= IsNonEmptyString(Item);
        }
    }
    if (!bOk)
    {
        Errors.Add(FString::Printf(TEXT("%s%s must be a list of non-empty strings"), *Label, *Key));
        return;
    }
    if (Pattern)
    {
        for (const FJsonValuePtr& Item : Value->AsArray())
        {
            if (!FullMatch(Item->AsString(), Pattern))
            {
                Errors.Add(FString::Printf(TEXT("%s%s has an invalid entry: %s"), *Label, *Key, *Item->AsString()));
            }
        }
    }
}

TArray<FString> StringList(const TSharedPtr<FJsonObject>& Payload, const FString& Key)
{
    TArray<FString> Result;
    const FJsonValuePtr Value = Field(Payload, Key);
    if (IsArray(Value))
    {
        for (const FJsonValuePtr& Item : Value->AsArray())
        {
            Result.Add(Item->AsString());
        }
    }
    return Result;
}

void ValidateCompare(TArray<FString>& Errors, const FJsonValuePtr& CompareSpec, const FString& Label)
{
    if (!IsObject(CompareSpec))
    {
        Errors.Add(Label + TEXT("compare must be an object"));
        return;
    }
    const TSharedPtr<FJsonObject> Spec = CompareSpec->AsObject();
    const FJsonValuePtr OpValue = Field(Spec, TEXT("op"));
    const FString Op = IsString(OpValue) ? OpValue->AsString() : FString();
    if (!IsString(OpValue) || !OneOf(Op, CompareOps))
    {
        Errors.Add(FString::Printf(TEXT("%scompare.op is unsupported: %s"), *Label, *PyRepr(OpValue)));
        return;
    }
    const bool bHasValue = Spec->HasField(TEXT("value"));
    const FJsonValuePtr Value = Field(Spec, TEXT("value"));
    if (Op == TEXT("exists"))
    {
        if (bHasValue && !IsNull(Value) && Value->Type != EJson::Boolean)
        {
            Errors.Add(Label + TEXT("exists takes no value or a boolean"));
        }
        return;
    }
    if (!bHasValue)
    {
        Errors.Add(FString::Printf(TEXT("%scompare.value is required for %s"), *Label, *Op));
        return;
    }
    if (Op == TEXT("lt") || Op == TEXT("le") || Op == TEXT("gt") || Op == TEXT("ge"))
    {
        if (!IsNumber(Value))
        {
            Errors.Add(FString::Printf(TEXT("%s%s needs a number"), *Label, *Op));
        }
    }
    else if (Op == TEXT("between"))
    {
        const bool bOk = IsArray(Value) && Value->AsArray().Num() == 2 && IsNumber(Value->AsArray()[0])
            && IsNumber(Value->AsArray()[1]) && Value->AsArray()[0]->AsNumber() <= Value->AsArray()[1]->AsNumber();
        if (!bOk)
        {
            Errors.Add(Label + TEXT("between needs [low, high] with low <= high"));
        }
    }
    else if (Op == TEXT("in") || Op == TEXT("not_in") || Op == TEXT("contains_all"))
    {
        if (!IsArray(Value) || Value->AsArray().Num() == 0)
        {
            Errors.Add(FString::Printf(TEXT("%s%s needs a non-empty list"), *Label, *Op));
        }
    }
    else if (Op == TEXT("wildcard"))
    {
        bool bOk = IsNonEmptyString(Value);
        if (!bOk && IsArray(Value) && Value->AsArray().Num() > 0)
        {
            bOk = true;
            for (const FJsonValuePtr& Item : Value->AsArray())
            {
                bOk &= IsNonEmptyString(Item);
            }
        }
        if (!bOk)
        {
            Errors.Add(Label + TEXT("wildcard needs a pattern or a list of patterns"));
        }
    }
}

void ValidateCheck(TArray<FString>& Errors, const FJsonValuePtr& CheckValue, int32 Index, TSet<FString>& Seen)
{
    const FString Label = FString::Printf(TEXT("checks[%d]."), Index);
    if (!IsObject(CheckValue))
    {
        Errors.Add(FString::Printf(TEXT("checks[%d] must be an object"), Index));
        return;
    }
    const TSharedPtr<FJsonObject> Check = CheckValue->AsObject();
    const FJsonValuePtr CheckId = Field(Check, TEXT("check_id"));
    if (!IsString(CheckId) || !FullMatch(CheckId->AsString(), IdPattern))
    {
        Errors.Add(Label + TEXT("check_id must match [A-Za-z0-9_.-]+"));
    }
    else if (Seen.Contains(CheckId->AsString()))
    {
        Errors.Add(FString::Printf(TEXT("%scheck_id is duplicated: %s"), *Label, *CheckId->AsString()));
    }
    else
    {
        Seen.Add(CheckId->AsString());
    }
    CheckType(Errors, Check, TEXT("enabled"), EJson::Boolean, Label);
    const FJsonValuePtr Capability = Field(Check, TEXT("capability"));
    if (!IsString(Capability) || !FullMatch(Capability->AsString(), CapabilityPattern))
    {
        Errors.Add(Label + TEXT("capability must look like Group.Name"));
    }
    const FJsonValuePtr Target = Field(Check, TEXT("target"));
    if (!IsNull(Target) && !IsString(Target))
    {
        Errors.Add(Label + TEXT("target must be a string or null"));
    }
    ValidateCompare(Errors, Field(Check, TEXT("compare")), Label);
    const FJsonValuePtr Severity = Field(Check, TEXT("severity"));
    if (!IsNull(Severity) && !(IsString(Severity) && OneOf(Severity->AsString(), CheckSeverities)))
    {
        Errors.Add(Label + TEXT("severity must be error, warning, info or null"));
    }
    if (Check->HasField(TEXT("fix_policy")))
    {
        const FJsonValuePtr FixPolicy = Field(Check, TEXT("fix_policy"));
        if (!(IsString(FixPolicy) && OneOf(FixPolicy->AsString(), FixLevels)))
        {
            Errors.Add(Label + TEXT("fix_policy must be one of auto_safe, assisted, manual"));
        }
    }
    if (Check->HasField(TEXT("message")) && !IsString(Field(Check, TEXT("message"))))
    {
        Errors.Add(Label + TEXT("message must be a string"));
    }
}

void ValidateWaiver(TArray<FString>& Errors, const FJsonValuePtr& WaiverValue, int32 Index)
{
    const FString Label = FString::Printf(TEXT("waivers[%d]."), Index);
    if (!IsObject(WaiverValue))
    {
        Errors.Add(FString::Printf(TEXT("waivers[%d] must be an object"), Index));
        return;
    }
    const TSharedPtr<FJsonObject> Waiver = WaiverValue->AsObject();
    for (const TCHAR* Key : {TEXT("asset"), TEXT("check_id"), TEXT("reason"), TEXT("by")})
    {
        if (!IsNonEmptyString(Field(Waiver, Key)))
        {
            Errors.Add(FString::Printf(TEXT("%s%s must be a non-empty string"), *Label, Key));
        }
    }
    const FJsonValuePtr Date = Field(Waiver, TEXT("date"));
    if (!IsString(Date) || !FullMatch(Date->AsString(), DatePattern))
    {
        Errors.Add(Label + TEXT("date must be YYYY-MM-DD"));
    }
    const FJsonValuePtr Expires = Field(Waiver, TEXT("expires"));
    if (!IsNull(Expires) && (!IsString(Expires) || !FullMatch(Expires->AsString(), DatePattern)))
    {
        Errors.Add(Label + TEXT("expires must be YYYY-MM-DD or null"));
    }
}

bool PathUnder(const FString& Path, FString Root)
{
    while (Root.EndsWith(TEXT("/")))
    {
        Root.LeftChopInline(1);
    }
    return Path.Equals(Root, ESearchCase::IgnoreCase) || Path.StartsWith(Root + TEXT("/"), ESearchCase::IgnoreCase);
}

TSharedPtr<FJsonValue> StringArrayValue(const TArray<FString>& Items)
{
    TArray<FJsonValuePtr> Values;
    for (const FString& Item : Items)
    {
        Values.Add(MakeShared<FJsonValueString>(Item));
    }
    return MakeShared<FJsonValueArray>(Values);
}

TSharedPtr<FJsonValue> NullableString(const FString& Value)
{
    return Value.IsEmpty() ? StaticCastSharedRef<FJsonValue>(MakeShared<FJsonValueNull>())
                           : StaticCastSharedRef<FJsonValue>(MakeShared<FJsonValueString>(Value));
}

FString StringOr(const TSharedPtr<FJsonObject>& Object, const FString& Key, const FString& Default = FString())
{
    const FJsonValuePtr Value = Field(Object, Key);
    return IsString(Value) ? Value->AsString() : Default;
}

TSharedRef<FJsonObject> CopyOrNew(const TSharedPtr<FJsonObject>& Source)
{
    return Source.IsValid() ? MakeShared<FJsonObject>(*Source) : MakeShared<FJsonObject>();
}

EArtCompareOp OpFromToken(const FString& Token)
{
    for (int32 Index = 0; Index < UE_ARRAY_COUNT(CompareOps); ++Index)
    {
        if (Token == CompareOps[Index])
        {
            return static_cast<EArtCompareOp>(Index);
        }
    }
    return EArtCompareOp::Eq;
}

EArtFixPolicy FixPolicyFromToken(const FString& Token)
{
    if (Token == TEXT("auto_safe"))
    {
        return EArtFixPolicy::AutoSafe;
    }
    return Token == TEXT("assisted") ? EArtFixPolicy::Assisted : EArtFixPolicy::Manual;
}

const TCHAR* FixPolicyToken(EArtFixPolicy Policy)
{
    return FixLevels[static_cast<int32>(Policy)];
}

EArtCheckSeverity CheckSeverityFromToken(const FString& Token)
{
    if (Token == TEXT("error"))
    {
        return EArtCheckSeverity::Error;
    }
    if (Token == TEXT("warning"))
    {
        return EArtCheckSeverity::Warning;
    }
    return Token == TEXT("info") ? EArtCheckSeverity::Info : EArtCheckSeverity::Inherit;
}
}

namespace ArtRuleJson
{
FString OpToken(EArtCompareOp Op)
{
    return CompareOps[static_cast<int32>(Op)];
}

bool WildcardMatch(const FString& Name, const FString& Pattern)
{
    // UE-style wildcard: * and ? only, case-insensitive, everything else literal (no [] classes).
    int32 N = 0;
    int32 P = 0;
    int32 Star = INDEX_NONE;
    int32 Mark = 0;
    while (N < Name.Len())
    {
        if (P < Pattern.Len() && Pattern[P] == TEXT('*'))
        {
            Star = P++;
            Mark = N;
        }
        else if (P < Pattern.Len() && (Pattern[P] == TEXT('?') || FChar::ToLower(Pattern[P]) == FChar::ToLower(Name[N])))
        {
            ++N;
            ++P;
        }
        else if (Star != INDEX_NONE)
        {
            P = Star + 1;
            N = ++Mark;
        }
        else
        {
            return false;
        }
    }
    while (P < Pattern.Len() && Pattern[P] == TEXT('*'))
    {
        ++P;
    }
    return P == Pattern.Len();
}

bool Compare(const FString& Op, const FJsonValuePtr& Actual, const FJsonValuePtr& Expected, bool& bOutResult, FString& OutError)
{
    bOutResult = false;
    if (!OneOf(Op, CompareOps))
    {
        OutError = FString::Printf(TEXT("unsupported op: %s"), *Op);
        return false;
    }
    if (Op == TEXT("exists"))
    {
        const bool bPresent = !IsNull(Actual) && !(IsString(Actual) && Actual->AsString().IsEmpty());
        bOutResult = IsNull(Expected) ? bPresent : bPresent == Truthy(Expected);
        return true;
    }
    if (IsNull(Actual))
    {
        OutError = TEXT("actual value is missing");
        return false;
    }
    if (Op == TEXT("eq") || Op == TEXT("ne"))
    {
        bOutResult = Same(Actual, Expected) == (Op == TEXT("eq"));
        return true;
    }
    if (Op == TEXT("lt") || Op == TEXT("le") || Op == TEXT("gt") || Op == TEXT("ge"))
    {
        if (!IsNumber(Actual) || !IsNumber(Expected))
        {
            OutError = Op + TEXT(" needs numbers");
            return false;
        }
        const double A = Actual->AsNumber();
        const double E = Expected->AsNumber();
        bOutResult = Op == TEXT("lt") ? A < E : Op == TEXT("le") ? A <= E : Op == TEXT("gt") ? A > E : A >= E;
        return true;
    }
    if (Op == TEXT("between"))
    {
        if (!IsNumber(Actual) || !IsArray(Expected) || Expected->AsArray().Num() != 2
            || !IsNumber(Expected->AsArray()[0]) || !IsNumber(Expected->AsArray()[1]))
        {
            OutError = TEXT("between needs a number and [low, high]");
            return false;
        }
        const double A = Actual->AsNumber();
        bOutResult = Expected->AsArray()[0]->AsNumber() <= A && A <= Expected->AsArray()[1]->AsNumber();
        return true;
    }
    if (Op == TEXT("in") || Op == TEXT("not_in"))
    {
        if (!IsArray(Expected))
        {
            OutError = Op + TEXT(" needs a list");
            return false;
        }
        bool bFound = false;
        for (const FJsonValuePtr& Item : Expected->AsArray())
        {
            bFound |= Same(Actual, Item);
        }
        bOutResult = bFound == (Op == TEXT("in"));
        return true;
    }
    if (Op == TEXT("wildcard"))
    {
        TArray<FJsonValuePtr> Patterns = IsArray(Expected) ? Expected->AsArray() : TArray<FJsonValuePtr>{Expected};
        bool bAllStrings = IsString(Actual);
        for (const FJsonValuePtr& Pattern : Patterns)
        {
            bAllStrings &= IsString(Pattern);
        }
        if (!bAllStrings)
        {
            OutError = TEXT("wildcard needs strings");
            return false;
        }
        for (const FJsonValuePtr& Pattern : Patterns)
        {
            bOutResult |= WildcardMatch(Actual->AsString(), Pattern->AsString());
        }
        return true;
    }
    // contains_all
    if (!IsArray(Actual) || !IsArray(Expected))
    {
        OutError = TEXT("contains_all needs lists");
        return false;
    }
    bOutResult = true;
    for (const FJsonValuePtr& Wanted : Expected->AsArray())
    {
        bool bHave = false;
        for (const FJsonValuePtr& Have : Actual->AsArray())
        {
            bHave |= Same(Wanted, Have);
        }
        bOutResult &= bHave;
    }
    return true;
}

bool InScope(const TArray<FString>& IncludePaths, const TArray<FString>& ExcludePaths,
             const TArray<FString>& NamePatterns, const FString& ObjectPath)
{
    FString Package = ObjectPath;
    int32 Dot = INDEX_NONE;
    if (Package.FindChar(TEXT('.'), Dot))
    {
        Package.LeftInline(Dot);
    }
    int32 Slash = INDEX_NONE;
    Package.FindLastChar(TEXT('/'), Slash);
    const FString Folder = Slash == INDEX_NONE ? FString() : Package.Left(Slash);
    const FString Name = Slash == INDEX_NONE ? Package : Package.Mid(Slash + 1);

    const TArray<FString> Includes = IncludePaths.Num() > 0 ? IncludePaths : TArray<FString>{TEXT("/Game")};
    if (!Includes.ContainsByPredicate([&Folder](const FString& Root) { return PathUnder(Folder, Root); }))
    {
        return false;
    }
    if (ExcludePaths.ContainsByPredicate([&Folder](const FString& Root) { return PathUnder(Folder, Root); }))
    {
        return false;
    }
    return NamePatterns.Num() == 0
        || NamePatterns.ContainsByPredicate([&Name](const FString& Pattern) { return WildcardMatch(Name, Pattern); });
}

TArray<FString> ValidateRule(const TSharedPtr<FJsonObject>& Payload)
{
    if (!Payload.IsValid())
    {
        return {TEXT("rule must be an object")};
    }
    TArray<FString> Errors;
    const FString Empty;
    if (StringOr(Payload, TEXT("schema")) != RuleSchema)
    {
        Errors.Add(FString::Printf(TEXT("schema must be %s"), RuleSchema));
    }
    const FJsonValuePtr RuleId = Field(Payload, TEXT("rule_id"));
    if (!IsString(RuleId) || !FullMatch(RuleId->AsString(), IdPattern))
    {
        Errors.Add(TEXT("rule_id must match [A-Za-z0-9_.-]+"));
    }
    CheckType(Errors, Payload, TEXT("display_name"), EJson::String, Empty);
    const FJsonValuePtr AssetClass = Field(Payload, TEXT("asset_class"));
    if (!IsString(AssetClass) || !FullMatch(AssetClass->AsString(), ClassPathPattern))
    {
        Errors.Add(TEXT("asset_class must be a class path such as /Script/Engine.Texture2D"));
    }
    CheckType(Errors, Payload, TEXT("enabled"), EJson::Boolean, Empty);
    CheckType(Errors, Payload, TEXT("active"), EJson::Boolean, Empty);
    CheckType(Errors, Payload, TEXT("composite"), EJson::Boolean, Empty, false);
    CheckType(Errors, Payload, TEXT("folder_order"), EJson::Number, Empty, false);
    const FString Policy = StringOr(Payload, TEXT("policy"));
    if (Policy != TEXT("Observe") && Policy != TEXT("Enforce"))
    {
        Errors.Add(TEXT("policy must be Observe or Enforce"));
    }
    const FString Severity = StringOr(Payload, TEXT("severity"));
    if (Severity != TEXT("error") && Severity != TEXT("warning"))
    {
        Errors.Add(TEXT("severity must be error or warning"));
    }
    CheckStrList(Errors, Payload, TEXT("groups"), Empty, IdPattern);
    CheckStrList(Errors, Payload, TEXT("tags"), Empty);
    CheckStrList(Errors, Payload, TEXT("include_paths"), Empty, PackagePathPattern);
    CheckStrList(Errors, Payload, TEXT("exclude_paths"), Empty, PackagePathPattern);
    CheckStrList(Errors, Payload, TEXT("name_patterns"), Empty);

    const FJsonValuePtr Checks = Field(Payload, TEXT("checks"));
    if (!IsArray(Checks))
    {
        Errors.Add(TEXT("checks must be an array"));
    }
    else
    {
        TSet<FString> Seen;
        for (int32 Index = 0; Index < Checks->AsArray().Num(); ++Index)
        {
            ValidateCheck(Errors, Checks->AsArray()[Index], Index, Seen);
        }
    }

    const FJsonValuePtr Composite = Field(Payload, TEXT("composite"));
    if (Composite.IsValid() && Composite->Type == EJson::Boolean && Composite->AsBool())
    {
        CheckStrList(Errors, Payload, TEXT("children"), Empty, IdPattern);
        const FJsonValuePtr Children = Field(Payload, TEXT("children"));
        if (!Truthy(Children))
        {
            Errors.Add(TEXT("composite rules need a non-empty children list"));
        }
        else if (IsString(RuleId) && StringList(Payload, TEXT("children")).Contains(RuleId->AsString()))
        {
            Errors.Add(TEXT("a composite rule cannot contain itself"));
        }
        const FJsonValuePtr Chain = Field(Payload, TEXT("chain"));
        if (Chain.IsValid() && !IsArray(Chain))
        {
            Errors.Add(TEXT("chain must be an array"));
        }
        else if (Chain.IsValid())
        {
            for (int32 Index = 0; Index < Chain->AsArray().Num(); ++Index)
            {
                const FJsonValuePtr& Step = Chain->AsArray()[Index];
                const bool bOk = IsObject(Step) && StringOr(Step->AsObject(), TEXT("via")) == TEXT("dependencies")
                    && IsString(Field(Step->AsObject(), TEXT("class")))
                    && FullMatch(StringOr(Step->AsObject(), TEXT("class")), ClassPathPattern);
                if (!bOk)
                {
                    Errors.Add(FString::Printf(TEXT("chain[%d] must be {via: dependencies, class: <class path>}"), Index));
                }
            }
        }
    }
    else if (Payload->HasField(TEXT("children")) || Payload->HasField(TEXT("chain")))
    {
        Errors.Add(TEXT("children/chain are only allowed on composite rules"));
    }

    const FJsonValuePtr Waivers = Field(Payload, TEXT("waivers"));
    if (Waivers.IsValid() && !IsArray(Waivers))
    {
        Errors.Add(TEXT("waivers must be an array"));
    }
    else if (Waivers.IsValid())
    {
        for (int32 Index = 0; Index < Waivers->AsArray().Num(); ++Index)
        {
            ValidateWaiver(Errors, Waivers->AsArray()[Index], Index);
        }
    }
    if (Payload->HasField(TEXT("provenance")) && !IsObject(Field(Payload, TEXT("provenance"))))
    {
        Errors.Add(TEXT("provenance must be an object"));
    }
    return Errors;
}

TArray<FString> ValidateRuleSet(const TSharedPtr<FJsonObject>& Payload)
{
    if (!Payload.IsValid())
    {
        return {TEXT("rule set must be an object")};
    }
    TArray<FString> Errors;
    const FString Empty;
    if (StringOr(Payload, TEXT("schema")) != RuleSetSchema)
    {
        Errors.Add(FString::Printf(TEXT("schema must be %s"), RuleSetSchema));
    }
    const FJsonValuePtr SetId = Field(Payload, TEXT("set_id"));
    if (!IsString(SetId) || !FullMatch(SetId->AsString(), IdPattern))
    {
        Errors.Add(TEXT("set_id must match [A-Za-z0-9_.-]+"));
    }
    CheckType(Errors, Payload, TEXT("display_name"), EJson::String, Empty);
    for (const TCHAR* Key : {TEXT("include_groups"), TEXT("include_rules"), TEXT("exclude_rules")})
    {
        CheckStrList(Errors, Payload, Key, Empty, IdPattern);
    }
    if (!Truthy(Field(Payload, TEXT("include_groups"))) && !Truthy(Field(Payload, TEXT("include_rules"))))
    {
        Errors.Add(TEXT("a rule set needs include_groups or include_rules"));
    }
    return Errors;
}

TArray<FString> ValidateImportCheck(const TSharedPtr<FJsonObject>& Payload, const TSet<FString>* KnownRuleIds)
{
    if (!Payload.IsValid())
    {
        return {TEXT("import check settings must be an object")};
    }
    TArray<FString> Errors;
    if (StringOr(Payload, TEXT("schema")) != ImportCheckSchema)
    {
        Errors.Add(FString::Printf(TEXT("schema must be %s"), ImportCheckSchema));
    }
    CheckType(Errors, Payload, TEXT("enabled"), EJson::Boolean, FString());
    const FJsonValuePtr Entries = Field(Payload, TEXT("entries"));
    if (!IsArray(Entries))
    {
        Errors.Add(TEXT("entries must be an array"));
        return Errors;
    }
    TSet<FString> Seen;
    for (int32 Index = 0; Index < Entries->AsArray().Num(); ++Index)
    {
        const FString Label = FString::Printf(TEXT("entries[%d]."), Index);
        const FJsonValuePtr& EntryValue = Entries->AsArray()[Index];
        if (!IsObject(EntryValue))
        {
            Errors.Add(FString::Printf(TEXT("entries[%d] must be an object"), Index));
            continue;
        }
        const TSharedPtr<FJsonObject> Entry = EntryValue->AsObject();
        const FJsonValuePtr RuleId = Field(Entry, TEXT("rule_id"));
        if (!IsString(RuleId) || !FullMatch(RuleId->AsString(), IdPattern))
        {
            Errors.Add(Label + TEXT("rule_id must match [A-Za-z0-9_.-]+"));
        }
        else if (Seen.Contains(RuleId->AsString()))
        {
            Errors.Add(FString::Printf(TEXT("%srule_id is duplicated: %s"), *Label, *RuleId->AsString()));
        }
        else
        {
            Seen.Add(RuleId->AsString());
            if (KnownRuleIds && !KnownRuleIds->Contains(RuleId->AsString()))
            {
                Errors.Add(FString::Printf(TEXT("%sunknown rule_id: %s"), *Label, *RuleId->AsString()));
            }
        }
        const FString Action = StringOr(Entry, TEXT("action"));
        if (Action != TEXT("MessageLog") && Action != TEXT("Popup") && Action != TEXT("Block"))
        {
            Errors.Add(Label + TEXT("action must be MessageLog, Popup or Block"));
        }
    }
    return Errors;
}

FArtRule RuleFromJson(const TSharedPtr<FJsonObject>& Payload)
{
    FArtRule Rule;
    Rule.Source = Payload;
    Rule.RuleId = StringOr(Payload, TEXT("rule_id"));
    Rule.DisplayName = StringOr(Payload, TEXT("display_name"));
    Rule.Groups = StringList(Payload, TEXT("groups"));
    if (IsNumber(Field(Payload, TEXT("folder_order"))))
    {
        Rule.FolderOrder = static_cast<int32>(Field(Payload, TEXT("folder_order"))->AsNumber());
    }
    Rule.AssetClass = FSoftClassPath(StringOr(Payload, TEXT("asset_class")));
    Rule.IncludePaths = StringList(Payload, TEXT("include_paths"));
    Rule.ExcludePaths = StringList(Payload, TEXT("exclude_paths"));
    Rule.NamePatterns = StringList(Payload, TEXT("name_patterns"));
    Rule.Policy = StringOr(Payload, TEXT("policy")) == TEXT("Enforce") ? EArtRulePolicy::Enforce : EArtRulePolicy::Observe;
    Rule.Tags = StringList(Payload, TEXT("tags"));
    Rule.bEnabled = Payload->GetBoolField(TEXT("enabled"));
    Rule.bActive = Payload->GetBoolField(TEXT("active"));
    Rule.Severity = StringOr(Payload, TEXT("severity")) == TEXT("warning") ? EArtRuleSeverity::Warning : EArtRuleSeverity::Error;
    bool bComposite = false;
    Payload->TryGetBoolField(TEXT("composite"), bComposite);
    Rule.bComposite = bComposite;
    Rule.Children = StringList(Payload, TEXT("children"));
    const FJsonValuePtr Chain = Field(Payload, TEXT("chain"));
    if (IsArray(Chain))
    {
        for (const FJsonValuePtr& Step : Chain->AsArray())
        {
            FArtChainStep& Out = Rule.Chain.AddDefaulted_GetRef();
            Out.Class = FSoftClassPath(StringOr(Step->AsObject(), TEXT("class")));
        }
    }
    for (const FJsonValuePtr& Value : Payload->GetArrayField(TEXT("checks")))
    {
        const TSharedPtr<FJsonObject> Object = Value->AsObject();
        FArtCheck& Check = Rule.Checks.AddDefaulted_GetRef();
        Check.Source = Object;
        Check.CheckId = StringOr(Object, TEXT("check_id"));
        Check.bEnabled = Object->GetBoolField(TEXT("enabled"));
        Check.Capability = StringOr(Object, TEXT("capability"));
        Check.Target = StringOr(Object, TEXT("target"));
        const TSharedPtr<FJsonObject> CompareSpec = Object->GetObjectField(TEXT("compare"));
        Check.Op = OpFromToken(StringOr(CompareSpec, TEXT("op")));
        if (CompareSpec->HasField(TEXT("value")))
        {
            Check.ValueJson = SerializeValue(Field(CompareSpec, TEXT("value")));
        }
        Check.Severity = CheckSeverityFromToken(StringOr(Object, TEXT("severity")));
        Check.FixPolicy = FixPolicyFromToken(StringOr(Object, TEXT("fix_policy"), TEXT("manual")));
        Check.Message = StringOr(Object, TEXT("message"));
    }
    const FJsonValuePtr Waivers = Field(Payload, TEXT("waivers"));
    if (IsArray(Waivers))
    {
        for (const FJsonValuePtr& Value : Waivers->AsArray())
        {
            const TSharedPtr<FJsonObject> Object = Value->AsObject();
            FArtWaiver& Waiver = Rule.Waivers.AddDefaulted_GetRef();
            Waiver.Source = Object;
            Waiver.Asset = StringOr(Object, TEXT("asset"));
            Waiver.CheckId = StringOr(Object, TEXT("check_id"));
            Waiver.Reason = StringOr(Object, TEXT("reason"));
            Waiver.By = StringOr(Object, TEXT("by"));
            Waiver.Date = StringOr(Object, TEXT("date"));
            Waiver.Expires = StringOr(Object, TEXT("expires"));
        }
    }
    return Rule;
}

TSharedRef<FJsonObject> RuleToJson(const FArtRule& Rule, TArray<FString>* OutErrors)
{
    // Start from the object the rule was read from so unknown keys (and their order) survive.
    TSharedRef<FJsonObject> Out = CopyOrNew(Rule.Source);
    Out->SetStringField(TEXT("schema"), RuleSchema);
    Out->SetStringField(TEXT("rule_id"), Rule.RuleId);
    Out->SetStringField(TEXT("display_name"), Rule.DisplayName);
    Out->SetField(TEXT("groups"), StringArrayValue(Rule.Groups));
    if (Out->HasField(TEXT("folder_order")) || Rule.FolderOrder != 0)
    {
        Out->SetNumberField(TEXT("folder_order"), Rule.FolderOrder);
    }
    Out->SetStringField(TEXT("asset_class"), Rule.AssetClass.ToString());
    Out->SetField(TEXT("include_paths"), StringArrayValue(Rule.IncludePaths));
    Out->SetField(TEXT("exclude_paths"), StringArrayValue(Rule.ExcludePaths));
    Out->SetField(TEXT("name_patterns"), StringArrayValue(Rule.NamePatterns));
    Out->SetStringField(TEXT("policy"), Rule.Policy == EArtRulePolicy::Enforce ? TEXT("Enforce") : TEXT("Observe"));
    Out->SetField(TEXT("tags"), StringArrayValue(Rule.Tags));
    Out->SetBoolField(TEXT("enabled"), Rule.bEnabled);
    Out->SetBoolField(TEXT("active"), Rule.bActive);
    Out->SetStringField(TEXT("severity"), Rule.Severity == EArtRuleSeverity::Warning ? TEXT("warning") : TEXT("error"));
    Out->SetBoolField(TEXT("composite"), Rule.bComposite);
    if (Rule.bComposite)
    {
        Out->SetField(TEXT("children"), StringArrayValue(Rule.Children));
        TArray<FJsonValuePtr> Chain;
        for (const FArtChainStep& Step : Rule.Chain)
        {
            TSharedRef<FJsonObject> StepObject = MakeShared<FJsonObject>();
            StepObject->SetStringField(TEXT("via"), TEXT("dependencies"));
            StepObject->SetStringField(TEXT("class"), Step.Class.ToString());
            Chain.Add(MakeShared<FJsonValueObject>(StepObject));
        }
        Out->SetArrayField(TEXT("chain"), Chain);
    }
    else
    {
        Out->RemoveField(TEXT("children"));
        Out->RemoveField(TEXT("chain"));
    }

    TArray<FJsonValuePtr> Checks;
    for (int32 Index = 0; Index < Rule.Checks.Num(); ++Index)
    {
        const FArtCheck& Check = Rule.Checks[Index];
        TSharedRef<FJsonObject> CheckObject = CopyOrNew(Check.Source);
        CheckObject->SetStringField(TEXT("check_id"), Check.CheckId);
        CheckObject->SetBoolField(TEXT("enabled"), Check.bEnabled);
        CheckObject->SetStringField(TEXT("capability"), Check.Capability);
        CheckObject->SetField(TEXT("target"), NullableString(Check.Target));
        TSharedRef<FJsonObject> CompareObject = MakeShared<FJsonObject>();
        CompareObject->SetStringField(TEXT("op"), OpToken(Check.Op));
        if (!Check.ValueJson.TrimStartAndEnd().IsEmpty())
        {
            FString Error;
            const FJsonValuePtr Value = ParseValue(Check.ValueJson, Error);
            if (Value.IsValid())
            {
                CompareObject->SetField(TEXT("value"), Value);
            }
            else if (OutErrors)
            {
                OutErrors->Add(FString::Printf(TEXT("checks[%d].value is not valid JSON: %s"), Index, *Error));
            }
        }
        CheckObject->SetObjectField(TEXT("compare"), CompareObject);
        static const TCHAR* const SeverityTokens[] = {nullptr, TEXT("error"), TEXT("warning"), TEXT("info")};
        const TCHAR* SeverityToken = SeverityTokens[static_cast<int32>(Check.Severity)];
        CheckObject->SetField(TEXT("severity"), SeverityToken
            ? StaticCastSharedRef<FJsonValue>(MakeShared<FJsonValueString>(SeverityToken))
            : StaticCastSharedRef<FJsonValue>(MakeShared<FJsonValueNull>()));
        CheckObject->SetStringField(TEXT("fix_policy"), FixPolicyToken(Check.FixPolicy));
        CheckObject->SetStringField(TEXT("message"), Check.Message);
        Checks.Add(MakeShared<FJsonValueObject>(CheckObject));
    }
    Out->SetArrayField(TEXT("checks"), Checks);

    TArray<FJsonValuePtr> Waivers;
    for (const FArtWaiver& Waiver : Rule.Waivers)
    {
        TSharedRef<FJsonObject> WaiverObject = CopyOrNew(Waiver.Source);
        WaiverObject->SetStringField(TEXT("asset"), Waiver.Asset);
        WaiverObject->SetStringField(TEXT("check_id"), Waiver.CheckId);
        WaiverObject->SetStringField(TEXT("reason"), Waiver.Reason);
        WaiverObject->SetStringField(TEXT("by"), Waiver.By);
        WaiverObject->SetStringField(TEXT("date"), Waiver.Date);
        WaiverObject->SetField(TEXT("expires"), NullableString(Waiver.Expires));
        Waivers.Add(MakeShared<FJsonValueObject>(WaiverObject));
    }
    Out->SetArrayField(TEXT("waivers"), Waivers);
    if (!Out->HasField(TEXT("provenance")))
    {
        TSharedRef<FJsonObject> Provenance = MakeShared<FJsonObject>();
        Provenance->SetStringField(TEXT("source"), TEXT("manual"));
        Out->SetObjectField(TEXT("provenance"), Provenance);
    }
    return Out;
}

FArtRuleSet RuleSetFromJson(const TSharedPtr<FJsonObject>& Payload)
{
    FArtRuleSet Set;
    Set.SetId = StringOr(Payload, TEXT("set_id"));
    Set.DisplayName = StringOr(Payload, TEXT("display_name"));
    Set.IncludeGroups = StringList(Payload, TEXT("include_groups"));
    Set.IncludeRules = StringList(Payload, TEXT("include_rules"));
    Set.ExcludeRules = StringList(Payload, TEXT("exclude_rules"));
    return Set;
}

TSharedPtr<FJsonObject> ParseObject(const FString& Text, FString& OutError)
{
    TSharedPtr<FJsonObject> Object;
    const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Text);
    if (!FJsonSerializer::Deserialize(Reader, Object) || !Object.IsValid())
    {
        OutError = Reader->GetErrorMessage().IsEmpty() ? TEXT("not a JSON object") : Reader->GetErrorMessage();
        return nullptr;
    }
    return Object;
}

FJsonValuePtr ParseValue(const FString& Text, FString& OutError)
{
    if (Text.TrimStartAndEnd().IsEmpty())
    {
        return nullptr;
    }
    // Wrap in an array so scalars (false, 1024, "TF_Nearest") parse the same way as lists.
    TArray<FJsonValuePtr> Values;
    const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(TEXT("[") + Text + TEXT("]"));
    if (!FJsonSerializer::Deserialize(Reader, Values) || Values.Num() != 1)
    {
        OutError = Reader->GetErrorMessage().IsEmpty() ? TEXT("expected exactly one JSON value") : Reader->GetErrorMessage();
        return nullptr;
    }
    return Values[0];
}

FString Serialize(const TSharedRef<FJsonObject>& Object)
{
    FString Text;
    WritePython(Text, MakeShared<FJsonValueObject>(Object), 2, 0);
    return Text + TEXT("\n");
}

FString SerializeValue(const FJsonValuePtr& Value)
{
    FString Text;
    WritePython(Text, Value, -1, 0);
    return Text;
}
}
