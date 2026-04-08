`timescale 1ns/1ps

// Minimal PL breathing-light demo:
// - led0 and led1 use complementary phase offsets, so they breathe in
//   opposite directions.
// - led2 uses a different phase step to keep an independent breathing rhythm.
module breathing_led #(
    parameter integer DIVIDER_BITS = 10,
    parameter integer PHASE_WIDTH = 8
) (
    input  wire clk,
    input  wire rst_n,
    output reg  led0,
    output reg  led1,
    output reg  led2
);
    localparam integer PWM_WIDTH = PHASE_WIDTH - 1;

    reg [DIVIDER_BITS-1:0] div_cnt;
    reg [PHASE_WIDTH-1:0] phase0;
    reg [PHASE_WIDTH-1:0] phase2;
    reg [PWM_WIDTH-1:0] pwm_cnt;

    wire phase_tick = (div_cnt == {DIVIDER_BITS{1'b1}});
    wire [PHASE_WIDTH-1:0] phase1 = phase0 ^ {1'b1, {(PHASE_WIDTH-1){1'b0}}};

    function [PWM_WIDTH-1:0] triangle;
        input [PHASE_WIDTH-1:0] phase;
        begin
            if (phase[PHASE_WIDTH-1]) begin
                triangle = ~phase[PHASE_WIDTH-2:0];
            end else begin
                triangle = phase[PHASE_WIDTH-2:0];
            end
        end
    endfunction

    wire [PWM_WIDTH-1:0] brightness0 = triangle(phase0);
    wire [PWM_WIDTH-1:0] brightness1 = triangle(phase1);
    wire [PWM_WIDTH-1:0] brightness2 = triangle(phase2);

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            div_cnt <= {DIVIDER_BITS{1'b0}};
            phase0 <= {PHASE_WIDTH{1'b0}};
            phase2 <= {PHASE_WIDTH{1'b0}};
            pwm_cnt <= {PWM_WIDTH{1'b0}};
            led0 <= 1'b0;
            led1 <= 1'b0;
            led2 <= 1'b0;
        end else begin
            div_cnt <= div_cnt + 1'b1;
            pwm_cnt <= pwm_cnt + 1'b1;

            if (phase_tick) begin
                phase0 <= phase0 + 1'b1;
                phase2 <= phase2 + 3'd3;
            end

            led0 <= (pwm_cnt < brightness0);
            led1 <= (pwm_cnt < brightness1);
            led2 <= (pwm_cnt < brightness2);
        end
    end
endmodule
