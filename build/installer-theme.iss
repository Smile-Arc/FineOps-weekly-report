// FineOps presentation only. Native Inno handlers remain responsible for all
// navigation, directory validation, installing, rollback and uninstall records.
const
  AppBG = $FAF8F6;
  AppCard = $FFFFFF;
  AppText = $352B18;
  AppSub = $817662;
  AppPrimary = $727F08;
  AppSoft = $EDF2E2;

var
  SideBar: TPanel;
  BrandTitle, BrandSubtitle, StepCaption, VersionCaption: TNewStaticText;
  HeaderTitle, HeaderSubtitle, FooterHint: TNewStaticText;
  StepLabels: array[0..3] of TNewStaticText;
  StepActive, CardSurface, BrandMark: TBitmapImage;
  NextAction, BackAction, CancelAction: TBitmapButton;
  WelcomeTitle, WelcomeIntro, WelcomeNote: TNewStaticText;
  FeatureTitles, FeatureDescriptions: array[0..2] of TNewStaticText;
  FeatureIcons: array[0..2] of TBitmapImage;
  WelcomeNoteSurface: TBitmapImage;
  ThemeReady: Boolean;
  CurrentStep: Integer;

function ThemeLabel(Parent: TWinControl; Text: String; Size: Integer;
  Bold: Boolean; Color: TColor): TNewStaticText;
begin
  Result := TNewStaticText.Create(WizardForm);
  Result.Parent := Parent;
  Result.AutoSize := False;
  Result.WordWrap := True;
  Result.ShowAccelChar := False;
  Result.Caption := Text;
  Result.Color := AppCard;
  Result.Font.Name := 'Microsoft YaHei UI';
  Result.Font.Size := Size;
  Result.Font.Color := Color;
  if Bold then Result.Font.Style := [fsBold];
end;

function ThemeImage(Parent: TWinControl; Asset: String): TBitmapImage;
begin
  Result := TBitmapImage.Create(WizardForm);
  Result.Parent := Parent;
  Result.Stretch := True;
  Result.PngImage.LoadFromFile(ExpandConstant('{tmp}\') + Asset + '.png');
end;

procedure NextActionClick(Sender: TObject);
begin
  if WizardForm.NextButton.Enabled then
    WizardForm.NextButton.OnClick(WizardForm.NextButton);
end;

procedure BackActionClick(Sender: TObject);
begin
  if WizardForm.BackButton.Enabled then
    WizardForm.BackButton.OnClick(WizardForm.BackButton);
end;

procedure CancelActionClick(Sender: TObject);
begin
  if WizardForm.CancelButton.Enabled then
    WizardForm.CancelButton.OnClick(WizardForm.CancelButton);
end;

function ThemeButton(Caption, Asset: String; Handler: TNotifyEvent): TBitmapButton;
begin
  Result := TBitmapButton.Create(WizardForm);
  Result.Parent := WizardForm;
  Result.Caption := Caption;
  Result.Stretch := True;
  Result.BackColor := AppBG;
  Result.Cursor := crHand;
  Result.TabStop := True;
  Result.PngImage.LoadFromFile(ExpandConstant('{tmp}\button-') + Asset + '.png');
  Result.OnClick := Handler;
end;

procedure ThemeKeyDown(Sender: TObject; var Key: Word; Shift: TShiftState);
begin
  if (Key = 13) and NextAction.Visible and NextAction.Enabled then
  begin
    Key := 0;
    if WizardForm.DirBrowseButton.Focused then
      WizardForm.DirBrowseButton.OnClick(WizardForm.DirBrowseButton)
    else if WizardForm.GroupBrowseButton.Focused then
      WizardForm.GroupBrowseButton.OnClick(WizardForm.GroupBrowseButton)
    else if BackAction.Focused then BackActionClick(BackAction)
    else if CancelAction.Focused then CancelActionClick(CancelAction)
    else NextActionClick(NextAction);
  end
  else if (Key = 27) and CancelAction.Visible and CancelAction.Enabled then
  begin
    Key := 0;
    CancelActionClick(CancelAction);
  end;
end;

procedure LayoutTheme(Sender: TObject);
var
  W, H, ContentW, ContentH, I: Integer;
begin
  if not ThemeReady then Exit;
  W := WizardForm.ClientWidth;
  H := WizardForm.ClientHeight;
  WizardForm.NextButton.Left := -ScaleX(400);
  WizardForm.BackButton.Left := -ScaleX(400);
  WizardForm.CancelButton.Left := -ScaleX(400);
  ContentW := W - ScaleX(236);
  ContentH := H - ScaleY(204);
  SideBar.SetBounds(0, 0, ScaleX(176), H);
  BrandMark.SetBounds(ScaleX(20), ScaleY(29), ScaleX(32), ScaleY(32));
  BrandTitle.SetBounds(ScaleX(62), ScaleY(24), ScaleX(112), ScaleY(32));
  BrandSubtitle.SetBounds(ScaleX(62), ScaleY(57), ScaleX(110), ScaleY(24));
  StepCaption.SetBounds(ScaleX(24), ScaleY(128), ScaleX(128), ScaleY(24));
  StepActive.SetBounds(ScaleX(12), ScaleY(166 + CurrentStep * 54), ScaleX(152), ScaleY(42));
  for I := 0 to 3 do
    StepLabels[I].SetBounds(ScaleX(24), ScaleY(175 + I * 54), ScaleX(140), ScaleY(25));
  VersionCaption.SetBounds(ScaleX(24), H - ScaleY(64), ScaleX(140), ScaleY(44));
  HeaderTitle.SetBounds(ScaleX(204), ScaleY(28), W - ScaleX(232), ScaleY(42));
  HeaderSubtitle.SetBounds(ScaleX(206), ScaleY(77), W - ScaleX(236), ScaleY(28));
  CardSurface.SetBounds(ScaleX(196), ScaleY(120), W - ScaleX(216), H - ScaleY(180));
  WizardForm.OuterNotebook.SetBounds(ScaleX(216), ScaleY(140), ContentW, ContentH);
  WizardForm.InnerNotebook.SetBounds(0, 0, ContentW, ContentH);
  FooterHint.SetBounds(ScaleX(204), H - ScaleY(45), ScaleX(160), ScaleY(24));
  CancelAction.SetBounds(W - ScaleX(404), H - ScaleY(52), ScaleX(120), ScaleY(40));
  BackAction.SetBounds(W - ScaleX(276), H - ScaleY(52), ScaleX(120), ScaleY(40));
  NextAction.SetBounds(W - ScaleX(148), H - ScaleY(52), ScaleX(128), ScaleY(40));

  WelcomeTitle.SetBounds(ScaleX(12), ScaleY(12), ContentW - ScaleX(24), ScaleY(40));
  WelcomeIntro.SetBounds(ScaleX(12), ScaleY(58), ContentW - ScaleX(24), ScaleY(30));
  for I := 0 to 2 do
  begin
    FeatureIcons[I].SetBounds(ScaleX(14), ScaleY(108 + I * 63), ScaleX(30), ScaleY(30));
    FeatureTitles[I].SetBounds(ScaleX(58), ScaleY(102 + I * 63), ContentW - ScaleX(76), ScaleY(26));
    FeatureDescriptions[I].SetBounds(ScaleX(58), ScaleY(130 + I * 63), ContentW - ScaleX(76), ScaleY(26));
  end;
  WelcomeNoteSurface.SetBounds(ScaleX(10), ContentH - ScaleY(54), ContentW - ScaleX(20), ScaleY(46));
  WelcomeNote.SetBounds(ScaleX(24), ContentH - ScaleY(42), ContentW - ScaleX(48), ScaleY(24));

  WizardForm.InfoBeforeClickLabel.Visible := False;
  WizardForm.InfoBeforeMemo.SetBounds(ScaleX(8), ScaleY(8), ContentW - ScaleX(16), ContentH - ScaleY(16));
  WizardForm.SelectDirLabel.SetBounds(ScaleX(8), ScaleY(18), ContentW - ScaleX(16), ScaleY(28));
  WizardForm.SelectDirBrowseLabel.SetBounds(ScaleX(8), ScaleY(58), ContentW - ScaleX(16), ScaleY(40));
  WizardForm.DirEdit.SetBounds(ScaleX(8), ScaleY(112), ContentW - ScaleX(120), ScaleY(32));
  WizardForm.DirBrowseButton.SetBounds(ContentW - ScaleX(104), ScaleY(110), ScaleX(96), ScaleY(36));
  WizardForm.DiskSpaceLabel.SetBounds(ScaleX(8), ContentH - ScaleY(42), ContentW - ScaleX(16), ScaleY(30));
  WizardForm.SelectStartMenuFolderLabel.SetBounds(ScaleX(8), ScaleY(18), ContentW - ScaleX(16), ScaleY(42));
  WizardForm.SelectStartMenuFolderBrowseLabel.SetBounds(ScaleX(8), ScaleY(70), ContentW - ScaleX(16), ScaleY(36));
  WizardForm.GroupEdit.SetBounds(ScaleX(8), ScaleY(122), ContentW - ScaleX(120), ScaleY(32));
  WizardForm.GroupBrowseButton.SetBounds(ContentW - ScaleX(104), ScaleY(120), ScaleX(96), ScaleY(36));
  WizardForm.NoIconsCheck.SetBounds(ScaleX(8), ContentH - ScaleY(52), ContentW - ScaleX(16), ScaleY(34));
  WizardForm.SelectTasksLabel.SetBounds(ScaleX(8), ScaleY(18), ContentW - ScaleX(16), ScaleY(54));
  WizardForm.TasksList.SetBounds(ScaleX(8), ScaleY(86), ContentW - ScaleX(16), ContentH - ScaleY(102));
  WizardForm.ReadyLabel.SetBounds(ScaleX(8), ScaleY(8), ContentW - ScaleX(16), ScaleY(48));
  WizardForm.ReadyMemo.SetBounds(ScaleX(8), ScaleY(68), ContentW - ScaleX(16), ContentH - ScaleY(80));
  WizardForm.StatusLabel.SetBounds(ScaleX(12), ScaleY(28), ContentW - ScaleX(24), ScaleY(28));
  WizardForm.FilenameLabel.SetBounds(ScaleX(12), ScaleY(70), ContentW - ScaleX(24), ScaleY(36));
  WizardForm.ProgressGauge.SetBounds(ScaleX(12), ScaleY(122), ContentW - ScaleX(24), ScaleY(20));
  WizardForm.FinishedHeadingLabel.SetBounds(ScaleX(12), ScaleY(12), ContentW - ScaleX(24), ScaleY(46));
  WizardForm.FinishedLabel.SetBounds(ScaleX(12), ScaleY(74), ContentW - ScaleX(24), ScaleY(150));
  WizardForm.RunList.SetBounds(ScaleX(12), ScaleY(236), ContentW - ScaleX(24), ContentH - ScaleY(248));
end;

function FinishMessage(NoMenu, Desktop: Boolean; Folder: String): String;
begin
  if not NoMenu then
    Result := '从开始菜单打开 FineOps 周报助手，或选择其中的“演示模式”。'
  else if Desktop then
    Result := '双击桌面上的 FineOps 周报助手即可启动。'
  else
    Result := '未创建快捷方式。可勾选“打开安装目录”，双击 FineOps周报助手.exe 启动。';
  if Desktop and (not NoMenu) then
    Result := Result + ' 也可使用桌面快捷方式。';
  Result := Result + #13#10#13#10 + '安装目录：' + Folder;
end;

procedure InitializeUninstallProgressForm;
begin
  UninstallProgressForm.Color := AppBG;
  UninstallProgressForm.Font.Name := 'Microsoft YaHei UI';
  UninstallProgressForm.Font.Color := AppText;
  UninstallProgressForm.PageNameLabel.Font.Name := 'Microsoft YaHei UI';
  UninstallProgressForm.PageNameLabel.Font.Style := [fsBold];
  UninstallProgressForm.PageNameLabel.Font.Color := AppPrimary;
  UninstallProgressForm.StatusLabel.Font.Name := 'Microsoft YaHei UI';
  UninstallProgressForm.StatusLabel.Font.Color := AppSub;
end;

procedure CurPageChanged(CurPageID: Integer);
var
  I: Integer;
  ActionAsset, ActionCaption: String;
begin
  if not ThemeReady then Exit;
  CurrentStep := 1;
  HeaderTitle.Caption := WizardForm.PageNameLabel.Caption;
  HeaderSubtitle.Caption := WizardForm.PageDescriptionLabel.Caption;
  FooterHint.Caption := '仅供当前用户安装';
  if CurPageID = wpWelcome then
  begin
    CurrentStep := 0;
    HeaderTitle.Caption := '安装 FineOps 周报助手';
    HeaderSubtitle.Caption := '准备好你的每周运维工作空间';
  end
  else if CurPageID = wpInfoBefore then
  begin
    HeaderTitle.Caption := '安装前了解一下';
    HeaderSubtitle.Caption := '了解安装范围、数据保留和首次使用方式。';
  end
  else if CurPageID = wpReady then
  begin
    CurrentStep := 2;
    HeaderTitle.Caption := '确认安装';
    HeaderSubtitle.Caption := '核对下面的选择，准备好后开始安装。';
  end
  else if CurPageID = wpInstalling then
  begin
    CurrentStep := 2;
    HeaderTitle.Caption := '正在安装';
    HeaderSubtitle.Caption := '正在准备程序文件，请稍候。';
  end
  else if CurPageID = wpFinished then
  begin
    CurrentStep := 3;
    WizardForm.FinishedLabel.Caption := FinishMessage(WizardNoIcons, WizardIsTaskSelected('desktopicon'), WizardDirValue);
    HeaderTitle.Caption := '已准备就绪';
    HeaderSubtitle.Caption := '安装完成，可以开始准备第一份周报了。';
  end;
  for I := 0 to 3 do
  begin
    if I = CurrentStep then
    begin StepLabels[I].Font.Color := AppPrimary; StepLabels[I].Color := AppSoft; end
    else
    begin StepLabels[I].Font.Color := AppSub; StepLabels[I].Color := AppCard; end;
  end;
  NextAction.Visible := WizardForm.NextButton.Visible;
  BackAction.Visible := WizardForm.BackButton.Visible;
  CancelAction.Visible := WizardForm.CancelButton.Visible;
  NextAction.Enabled := WizardForm.NextButton.Enabled;
  BackAction.Enabled := WizardForm.BackButton.Enabled;
  CancelAction.Enabled := WizardForm.CancelButton.Enabled;
  // Native buttons own Alt accelerators. Mirroring '&' on custom buttons or
  // also handling Alt in KeyPreview can navigate twice from a single key.
  ActionCaption := WizardForm.NextButton.Caption;
  StringChangeEx(ActionCaption, '&', '', True);
  NextAction.Caption := ActionCaption;
  ActionAsset := 'next';
  if CurPageID = wpReady then ActionAsset := 'install'
  else if CurPageID = wpFinished then ActionAsset := 'finish';
  NextAction.PngImage.LoadFromFile(ExpandConstant('{tmp}\button-') + ActionAsset + '.png');
  // Inno relies on Visible/Showing for cancellation and window closing.
  // Preserve the native controls and state, place them outside the client area,
  // and route the visible, accessible custom buttons through their handlers.
  WizardForm.NextButton.Left := -ScaleX(400);
  WizardForm.BackButton.Left := -ScaleX(400);
  WizardForm.CancelButton.Left := -ScaleX(400);
  WizardForm.NextButton.TabStop := False;
  WizardForm.BackButton.TabStop := False;
  WizardForm.CancelButton.TabStop := False;
  LayoutTheme(WizardForm);
  if (CurPageID = wpWelcome) or (CurPageID = wpReady) or (CurPageID = wpFinished) then
    if NextAction.CanFocus then WizardForm.ActiveControl := NextAction;
end;

procedure ApplyNativeFonts(Parent: TWinControl);
var
  I: Integer;
  Control: TControl;
begin
  for I := 0 to Parent.ControlCount - 1 do
  begin
    Control := Parent.Controls[I];
    if Control is TNewStaticText then
    begin
      TNewStaticText(Control).Font.Name := 'Microsoft YaHei UI';
      TNewStaticText(Control).Font.Size := 10;
      TNewStaticText(Control).Font.Color := AppText;
    end
    else if Control is TNewButton then
    begin
      TNewButton(Control).Font.Name := 'Microsoft YaHei UI';
      TNewButton(Control).Font.Size := 10;
    end
    else if Control is TMemo then
    begin
      TMemo(Control).Font.Name := 'Microsoft YaHei UI';
      TMemo(Control).Font.Size := 10;
      TMemo(Control).Font.Color := AppText;
    end;
    if Control is TWinControl then ApplyNativeFonts(TWinControl(Control));
  end;
end;

procedure InitializeWizard;
var
  I: Integer;
begin
  ExtractTemporaryFiles('*.png');
  WizardForm.Font.Name := 'Microsoft YaHei UI';
  WizardForm.Font.Size := 10;
  WizardForm.Font.Color := AppText;
  ApplyNativeFonts(WizardForm);
  WizardForm.Color := AppBG;
  WizardForm.BorderStyle := bsSizeable;
  WizardForm.BorderIcons := [biSystemMenu, biMinimize, biMaximize];
  WizardForm.ClientWidth := ScaleX(820);
  WizardForm.ClientHeight := ScaleY(580);
  WizardForm.Constraints.MinWidth := WizardForm.Width - ScaleX(40);
  WizardForm.Constraints.MinHeight := WizardForm.Height - ScaleY(40);
  WizardForm.OuterNotebook.Align := alNone;
  WizardForm.InnerNotebook.Align := alNone;
  WizardForm.WelcomePage.Color := AppCard;
  WizardForm.InnerPage.Color := AppCard;
  WizardForm.FinishedPage.Color := AppCard;
  for I := 0 to WizardForm.InnerNotebook.PageCount - 1 do
    WizardForm.InnerNotebook.Pages[I].Color := AppCard;
  WizardForm.MainPanel.Visible := False;
  WizardForm.Bevel.Visible := False;
  WizardForm.Bevel1.Visible := False;
  WizardForm.WizardBitmapImage.Visible := False;
  WizardForm.WizardBitmapImage2.Visible := False;
  WizardForm.WizardSmallBitmapImage.Visible := False;
  WizardForm.SelectDirBitmapImage.Visible := False;
  WizardForm.SelectGroupBitmapImage.Visible := False;
  WizardForm.WelcomeLabel1.Visible := False;
  WizardForm.WelcomeLabel2.Visible := False;
  WizardForm.InfoBeforeMemo.BorderStyle := bsNone;
  WizardForm.InfoBeforeMemo.UseRichEdit := False;
  WizardForm.InfoBeforeMemo.Color := AppCard;
  WizardForm.ReadyMemo.BorderStyle := bsNone;
  WizardForm.ReadyMemo.Color := AppCard;
  WizardForm.ReadyMemo.WordWrap := True;
  WizardForm.ReadyMemo.ScrollBars := ssVertical;
  WizardForm.TasksList.BorderStyle := bsNone;
  WizardForm.TasksList.Color := AppCard;
  WizardForm.TasksList.MinItemHeight := ScaleY(34);
  WizardForm.RunList.Color := AppCard;
  WizardForm.RunList.Font.Name := 'Microsoft YaHei UI';
  WizardForm.TasksList.Font.Name := 'Microsoft YaHei UI';
  WizardForm.DirEdit.Font.Name := 'Microsoft YaHei UI';
  WizardForm.GroupEdit.Font.Name := 'Microsoft YaHei UI';
  WizardForm.NoIconsCheck.Font.Name := 'Microsoft YaHei UI';
  WizardForm.NextButton.Anchors := [];
  WizardForm.BackButton.Anchors := [];
  WizardForm.CancelButton.Anchors := [];

  SideBar := TPanel.Create(WizardForm);
  SideBar.Parent := WizardForm;
  SideBar.BevelOuter := bvNone;
  SideBar.ParentBackground := False;
  SideBar.Color := AppCard;
  BrandMark := ThemeImage(SideBar, 'chart');
  BrandTitle := ThemeLabel(SideBar, 'FineOps', 17, True, AppText);
  BrandSubtitle := ThemeLabel(SideBar, '周报助手', 10, False, AppSub);
  StepCaption := ThemeLabel(SideBar, '安装向导', 10, False, AppSub);
  StepActive := ThemeImage(SideBar, 'step-active');
  StepLabels[0] := ThemeLabel(SideBar, '01   欢迎使用', 11, False, AppSub);
  StepLabels[1] := ThemeLabel(SideBar, '02   安装设置', 11, False, AppSub);
  StepLabels[2] := ThemeLabel(SideBar, '03   开始安装', 11, False, AppSub);
  StepLabels[3] := ThemeLabel(SideBar, '04   完成', 11, False, AppSub);
  VersionCaption := ThemeLabel(SideBar, 'Windows x64' + #13#10 + 'v{#AppVersion}', 9, False, AppSub);
  CardSurface := ThemeImage(WizardForm, 'card');
  CardSurface.SendToBack;
  HeaderTitle := ThemeLabel(WizardForm, '', 20, True, AppText);
  HeaderTitle.Color := AppBG;
  HeaderSubtitle := ThemeLabel(WizardForm, '', 10, False, AppSub);
  HeaderSubtitle.Color := AppBG;
  FooterHint := ThemeLabel(WizardForm, '', 9, False, AppSub);
  FooterHint.Color := AppBG;
  NextAction := ThemeButton('下一步', 'next', @NextActionClick);
  BackAction := ThemeButton('上一步', 'back', @BackActionClick);
  CancelAction := ThemeButton('取消', 'cancel', @CancelActionClick);
  WelcomeTitle := ThemeLabel(WizardForm.WelcomePage, '让每周运维周报更轻松', 18, True, AppText);
  WelcomeIntro := ThemeLabel(WizardForm.WelcomePage, '从指标采集到结果交付，按你的工作顺序完成。', 11, False, AppSub);
  FeatureIcons[0] := ThemeImage(WizardForm.WelcomePage, 'chart');
  FeatureIcons[1] := ThemeImage(WizardForm.WelcomePage, 'check');
  FeatureIcons[2] := ThemeImage(WizardForm.WelcomePage, 'report');
  FeatureTitles[0] := ThemeLabel(WizardForm.WelcomePage, '采集平台指标', 11, True, AppText);
  FeatureTitles[1] := ThemeLabel(WizardForm.WelcomePage, '先看清数据，再确认', 11, True, AppText);
  FeatureTitles[2] := ThemeLabel(WizardForm.WelcomePage, '生成周报，完成登记', 11, True, AppText);
  FeatureDescriptions[0] := ThemeLabel(WizardForm.WelcomePage, '汇总服务器、应用与运维平台数据', 10, False, AppSub);
  FeatureDescriptions[1] := ThemeLabel(WizardForm.WelcomePage, '核对来源、缺失原因与预警依据', 10, False, AppSub);
  FeatureDescriptions[2] := ThemeLabel(WizardForm.WelcomePage, '确认后生成 Excel，按需填报飞书', 10, False, AppSub);
  WelcomeNoteSurface := ThemeImage(WizardForm.WelcomePage, 'note');
  WelcomeNote := ThemeLabel(WizardForm.WelcomePage, '无需安装 Python  ·  升级和卸载保留用户数据', 10, False, AppPrimary);
  WelcomeNote.Color := AppSoft;
  WizardForm.FinishedHeadingLabel.Font.Name := 'Microsoft YaHei UI';
  WizardForm.FinishedHeadingLabel.Font.Size := 18;
  WizardForm.KeyPreview := True;
  WizardForm.OnKeyDown := @ThemeKeyDown;
  ThemeReady := True;
  WizardForm.OnResize := @LayoutTheme;
  LayoutTheme(WizardForm);
end;
